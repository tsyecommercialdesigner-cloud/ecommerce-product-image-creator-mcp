"""Stdio server with offline preparation and opt-in Team Form submission."""

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp import types
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from pydantic import Field, ValidationError

from ecommerce_product_image_creator import config, offline_submission
from ecommerce_product_image_creator.artifact_reader import (
    ArtifactReadError,
    read_artifact,
)
from ecommerce_product_image_creator.domain import (
    Confirmation,
    ExecutionSnapshot,
    PromptRevision,
    Reference,
    ReferenceCategory,
    Revision,
    Task,
    TaskStatus,
)
from ecommerce_product_image_creator.preparation import (
    PreparationError,
    _observations,
    prepare_form,
    prepare_mock,
    read_prepare_response,
    read_prepared,
)
from ecommerce_product_image_creator.storage import ResourceBudget, Store
from ecommerce_product_image_creator.task_view import ReadOnlyStore, read_task_view
from ecommerce_product_image_creator.tasks import LocalEligibility, OperationScope

_REQUIRED = ("ref_id", "category", "path", "mime")
_EXAMPLES = [
    {
        "ref_id": "front",
        "category": "form",
        "path": "products/front.png",
        "mime": "image/png",
    },
    {
        "ref_id": "label",
        "category": "artwork",
        "path": "design/label.jpg",
        "mime": "image/jpeg",
    },
]
_REFERENCE_SCHEMA: dict[str, Any] = {
    "required": list(_REQUIRED),
    "properties": {
        "ref_id": {
            "type": "string",
            "minLength": 1,
            "description": "Unique within the task inputs",
        },
        "category": {"type": "string", "enum": ["form", "artwork"]},
        "path": {
            "type": "string",
            "minLength": 1,
            "description": "Local file under PRODUCT_IMAGE_INPUT_ROOT, relative to that directory or absolute. No sandbox paths or URLs.",
        },
        "mime": {"type": "string", "enum": ["image/png", "image/jpeg"]},
        **{
            k: {"type": ["string", "null"]}
            for k in ("view", "region", "version", "importance", "purpose")
        },
        "observations": {
            "type": ["array", "null"],
            "items": {"type": "object"},
        },
    },
    "examples": _EXAMPLES,
}
_ReferenceInput = Annotated[dict[str, Any], Field(json_schema_extra=_REFERENCE_SCHEMA)]


def _local_references(
    root: Path, refs: list[dict[str, Any]], stage: str
) -> list[dict[str, Any]]:
    """Resolve only against the configured input root. Leave link checks to read_reference."""
    result = []
    ids = set()
    for index, item in enumerate(refs):
        prefix = f"references[{index}]: "
        missing = [
            k
            for k in _REQUIRED
            if not isinstance(item.get(k), str) or not item[k].strip()
        ]
        if missing:
            present = ", ".join(k for k in _REQUIRED if k in item) or "none"
            raise ToolError(
                prefix
                + f"missing or invalid {', '.join(missing)}; recognized keys: {present}. "
                'Use {"ref_id":"front","category":"form","path":"products/front.png","mime":"image/png"} for a local photo; use category artwork for design.'
            )
        if item["ref_id"] in ids:
            raise ToolError(prefix + "duplicate ref_id; use distinct IDs")
        ids.add(item["ref_id"])
        if item["category"] not in ("form", "artwork"):
            raise ToolError(prefix + "category must be form or artwork")
        if stage == "mock" and item["category"] != "artwork":
            raise ToolError(
                prefix
                + "Mock accepts artwork only; use artifact_id for the reviewed Form"
            )
        if item["mime"] not in ("image/png", "image/jpeg"):
            raise ToolError(prefix + "mime must be image/png or image/jpeg")
        path = Path(item["path"])
        if (
            ".." in path.parts
            or ":" in item["path"][len(path.drive) :]
            or (path.anchor and not path.is_absolute())
            or not path.name
            or (path.is_absolute() and not path.is_relative_to(root))
        ):
            raise ToolError(
                prefix
                + "path must be a local file under PRODUCT_IMAGE_INPUT_ROOT; no URLs, sandbox paths or traversal"
            )
        result.append({**item, "path": str(root / path)})
    form = sum(item["category"] == "form" for item in result)
    if stage == "mock" and not 1 <= len(result) <= 2:
        raise ToolError(
            "Mock requires 1-2 artwork designs and a reviewed Form artifact."
        )
    if stage == "form" and (not 1 <= form <= 6 or len(result) - form > 2):
        raise ToolError(
            "Form requires 1-6 form photos. Artwork is optional (0-2 designs) until Mock."
        )
    return result


class _SanitizedMCPServer(MCPServer):
    """Keep rejected argument values out of client-visible SDK errors."""

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> types.CallToolResult | types.InputRequiredResult:
        try:
            result = await super().call_tool(name, arguments, context)
            if (
                name in {"get_product_image_task", "get_product_image_file"}
                and isinstance(result, types.CallToolResult)
                and not result.is_error
                and isinstance(result.structured_content, dict)
            ):
                from .image_preview import original_image, preview

                state = Path(os.environ["PRODUCT_IMAGE_STATE_DIR"]).resolve(strict=True)
                budget = ResourceBudget(
                    int(os.environ["PRODUCT_IMAGE_MAX_INPUT_BYTES"]),
                    int(os.environ["PRODUCT_IMAGE_MAX_PIXELS"]),
                    int(os.environ["PRODUCT_IMAGE_MAX_DECODED_BYTES"]),
                )
                try:
                    if name == "get_product_image_file":
                        result.content.append(
                            original_image(result.structured_content, state, budget)
                        )
                        return result
                    content = preview(result.structured_content, state, budget)
                except (OSError, ValueError, MemoryError):
                    raise ToolError(
                        "Artifact file cannot be safely previewed"
                    ) from None
                if content is not None:
                    image, markdown = content
                    result.content.append(image)
                    result.content.append(
                        types.TextContent(
                            type="text",
                            text=f"图片正文预览（如 Host 支持本地 Markdown）：{markdown}",
                        )
                    )
            return result
        except ToolError as error:
            if isinstance(error, UnexpectedToolError):
                raise UnexpectedToolError("Tool execution failed") from None
            if isinstance(error.__cause__, ValidationError):
                if name in {"prepare_product_image", "confirm_mock_inputs"}:
                    raise ToolError(
                        "Invalid tool arguments: references must be an array of objects with ref_id, category, path, mime; stage for preparation must be form or mock"
                    ) from None
                raise ToolError("Invalid tool arguments") from None
            raise


server = _SanitizedMCPServer("ecommerce-product-image-creator", version="0.1.0")


@server.tool(
    name="submit_product_image",
    description="Submit a prepared first operation; Team Live may incur generation charges.",
)
def submit_product_image(
    task_id: str,
    revision: int,
    input_digest: str,
    stage: str,
    prompt_revision: int,
    prompt_digest: str,
    execution_digest: str,
    operation_id: str,
    form_revision: int | None = None,
    form_artifact_digest: str | None = None,
) -> dict[str, Any]:
    """Recover immutable execution data; public inputs never establish trust."""
    try:
        from . import config, team_transport

        team_settings = team_transport.TeamSettings.from_environment()
        team_live = team_settings.enabled and team_settings.generation_enabled
        if team_live:
            # Check configuration before registering any business intent.
            config.load_config()
        root = Path(os.environ["PRODUCT_IMAGE_INPUT_ROOT"]).resolve(strict=True)
        state = Path(os.environ["PRODUCT_IMAGE_STATE_DIR"]).resolve(strict=True)
        if (
            not root.is_dir()
            or not state.is_dir()
            or root.is_relative_to(state)
            or state.is_relative_to(root)
            or not (state / "tasks.sqlite").is_file()
        ):
            raise ValueError("Invalid configuration")
        budget = ResourceBudget(
            int(os.environ["PRODUCT_IMAGE_MAX_INPUT_BYTES"]),
            int(os.environ["PRODUCT_IMAGE_MAX_PIXELS"]),
            int(os.environ["PRODUCT_IMAGE_MAX_DECODED_BYTES"]),
        )
        store = Store(state / "tasks.sqlite")
        if team_live:
            LocalEligibility(store, root, budget, team_live=True)
        saved = read_prepared(store, task_id, revision)
        if saved["digest_version"] != 2 or not saved["snapshot_payload"]:
            raise ValueError("Complete v2 snapshot required")
        snapshot = ExecutionSnapshot.from_payload(saved["snapshot_payload"])
        if (
            snapshot.task_id,
            snapshot.revision,
            snapshot.input_digest,
            snapshot.stage,
            snapshot.prompt_revision,
            snapshot.prompt_digest,
            snapshot.execution_digest,
        ) != (
            task_id,
            revision,
            input_digest,
            stage,
            prompt_revision,
            prompt_digest,
            execution_digest,
        ):
            raise ValueError("Request does not match frozen execution")
        source = saved["form_source"]
        if stage == "mock":
            if not source or (source["form_revision"], source["sha256"]) != (
                form_revision,
                form_artifact_digest,
            ):
                raise ValueError("FORM_SOURCE_MISMATCH")
        elif (
            stage != "form"
            or form_revision is not None
            or form_artifact_digest is not None
        ):
            raise ValueError("Invalid stage source")
        with closing(store._connect()) as db:
            task_row = db.execute(
                "SELECT input_digest,instructions,status FROM task WHERE task_id=?",
                (task_id,),
            ).fetchone()
            latest = db.execute(
                "SELECT MAX(revision) FROM revision WHERE task_id=?", (task_id,)
            ).fetchone()
            eligibility = db.execute(
                "SELECT confirmation_id FROM local_eligibility WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            candidate = db.execute(
                "SELECT 1 FROM candidate_eligibility WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            retry = db.execute(
                "SELECT 1 FROM operation_attempt WHERE attempt_id=(SELECT attempt_id FROM operation WHERE operation_id=?) AND sequence<>1",
                (operation_id,),
            ).fetchone()
            risk_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_consumption'"
            ).fetchone()
            linked = (
                risk_table
                and db.execute(
                    "SELECT 1 FROM risk_consumption WHERE linked_operation=?",
                    (operation_id,),
                ).fetchone()
            )
        if latest and latest[0] != revision:
            raise ValueError("STALE_TASK_REVISION")
        if (
            not task_row
            or not latest
            or (not eligibility and not team_live)
            or candidate
            or retry
            or linked
        ):
            raise ValueError("First-operation eligibility is unavailable")
        task = Task(task_id, task_row[0], task_row[1], TaskStatus(task_row[2]))
        rev = Revision(task_id, revision, input_digest)
        prompt = PromptRevision.from_text(
            task_id, revision, prompt_revision, stage, saved["prompt"]
        )
        refs = [
            Reference(
                item["ref_id"],
                ReferenceCategory(item["category"]),
                Path("."),
                item["mime"],
                item["byte_count"],
                item["sha256"],
                view=item["view"],
                region=item["region"],
                version=item["version"],
                importance=item["importance"],
                purpose=item.get("purpose"),
                observations=_observations(item.get("observations")),
                task_id=task_id,
            )
            for item in saved["references"]
        ]
        scope = OperationScope(**saved["operation_scope"])
        confirmation = Confirmation(
            task_id,
            revision,
            input_digest,
            prompt_digest,
            prompt_revision,
            execution_digest,
            confirmation_id=eligibility[0] if eligibility else "team-" + operation_id,
        )
        service = LocalEligibility(store, root, budget, team_live=team_live)
        if team_live and not eligibility:
            service.prepare(
                task,
                rev,
                refs,
                prompt,
                snapshot,
                confirmation,
                operation_id,
                scope,
                expires_at=time.time() + 300,
            )
        result = offline_submission.submit_offline(
            service,
            task,
            rev,
            refs,
            prompt,
            snapshot,
            confirmation,
            operation_id,
            scope,
            require_first_authorizations=not team_live,
            team_live=team_live,
        )
        with closing(store._connect()) as db:
            boundary = db.execute(
                "SELECT phase FROM attempt_transport_evidence WHERE attempt_id=?",
                (result.attempt_id,),
            ).fetchone()
            upstream = db.execute(
                "SELECT upstream_id FROM attempt WHERE attempt_id=?",
                (result.attempt_id,),
            ).fetchone()
        return {
            "task_id": task_id,
            "revision": revision,
            "stage": stage,
            "prompt_revision": prompt_revision,
            "prompt_digest": prompt_digest,
            "execution_digest": execution_digest,
            "operation_id": operation_id,
            "attempt_id": result.attempt_id,
            "state": result.state,
            "upstream_id": upstream[0] if upstream else None,
            "intent_recorded": True,
            "replayed": result.replayed,
            "send_boundary": boundary[0] if boundary else "unknown",
            "delivery": result.local_delivery,
            "cost": "unknown",
            "human_action_required": result.state == "unknown",
        }
    except offline_submission.SubmissionError as error:
        if str(error) == "Prompt brand conflict requires clarification":
            raise ToolError("Prompt brand conflict requires clarification") from None
        if str(error) == "FORM_REVIEW_UNVERIFIED_OR_INVALID":
            raise ToolError("FORM_REVIEW_UNVERIFIED_OR_INVALID") from None
        if str(error) == "FORM_ARTIFACT_INVALID":
            raise ToolError("FORM_ARTIFACT_INVALID") from None
        if str(error) == "Business clarification is required":
            raise ToolError("BUSINESS_CLARIFICATION_REQUIRED") from None
        raise ToolError("Submission cannot be safely authorized or completed") from None
    except ValueError as error:
        if str(error) == "FORM_SOURCE_MISMATCH":
            raise ToolError("FORM_SOURCE_MISMATCH") from None
        if str(error) == "STALE_TASK_REVISION":
            raise ToolError("STALE_TASK_REVISION") from None
        raise ToolError("Submission cannot be safely authorized or completed") from None
    except (KeyError, OSError, TypeError, sqlite3.Error):
        raise ToolError("Submission cannot be safely authorized or completed") from None


@server.tool(
    name="get_product_image_task",
    description="Read local task history or explicitly request a Team remote refresh.",
)
def get_product_image_task(
    task_id: str,
    attempt_id: str | None = None,
    stage: str | None = None,
    revision: int | None = None,
    artifact_id: str | None = None,
    refresh_remote: bool = False,
) -> dict[str, Any]:
    """Read local evidence; a remote refresh requires explicit opt-in and policy."""
    single_artifact = any(x is not None for x in (stage, revision, artifact_id))
    if single_artifact and refresh_remote:
        raise ToolError("Remote refresh is unavailable for a single artifact query")
    if single_artifact and (
        stage not in ("form", "mock")
        or revision is None
        or not attempt_id
        or not artifact_id
    ):
        raise ToolError(
            "Single artifact query requires stage, revision, attempt ID and artifact ID"
        )
    try:
        root = Path(os.environ["PRODUCT_IMAGE_INPUT_ROOT"]).resolve(strict=True)
        state = Path(os.environ["PRODUCT_IMAGE_STATE_DIR"]).resolve(strict=True)
        if (
            not root.is_dir()
            or not state.is_dir()
            or root.is_relative_to(state)
            or state.is_relative_to(root)
            or not (state / "tasks.sqlite").is_file()
        ):
            raise ValueError("Invalid configuration")
        budget = ResourceBudget(
            int(os.environ["PRODUCT_IMAGE_MAX_INPUT_BYTES"]),
            int(os.environ["PRODUCT_IMAGE_MAX_PIXELS"]),
            int(os.environ["PRODUCT_IMAGE_MAX_DECODED_BYTES"]),
        )
        if not single_artifact:
            from .team_delivery import advance

            if not (state / "tasks.sqlite").exists():
                raise ToolError(
                    "Task not found. Start with prepare_product_image stage=form without task_id."
                )

            reconciliation = None
            if (
                refresh_remote
                and config.team_mode_enabled()
                and all(
                    os.environ.get(name, "").lower() == "true"
                    for name in ("ENABLE_REAL_GENERATION", "ENABLE_TEAM_QUERY")
                )
            ):
                try:
                    advance(
                        Store(state / "tasks.sqlite"),
                        task_id,
                        state,
                        budget,
                        attempt_id=attempt_id,
                    )
                except (ValueError, OSError, sqlite3.Error):
                    reconciliation = "team_reconciliation_incomplete"
            elif refresh_remote:
                reconciliation = "team_refresh_disabled"
            view = read_task_view(
                ReadOnlyStore(state / "tasks.sqlite"),
                task_id,
                state,
                budget,
                attempt_id=attempt_id,
            )
            if reconciliation:
                view["team_reconciliation"] = reconciliation
            return view
        assert (
            stage in ("form", "mock")
            and revision is not None
            and attempt_id
            and artifact_id
        )
        artifact = read_artifact(
            ReadOnlyStore(state / "tasks.sqlite"),
            task_id,
            stage,
            revision,
            attempt_id,
            artifact_id,
            state,
            budget,
            include_content=False,
        )
        if (
            artifact["delivery_status"] == "delivered"
            and artifact["file"]["state"] != "verified"
        ):
            raise ToolError("Artifact file cannot be safely previewed")
        return artifact
    except (ArtifactReadError, KeyError, OSError, ValueError, sqlite3.Error) as error:
        if isinstance(error, ValueError) and str(error) == "task_not_found":
            raise ToolError(
                "Task not found. Use the task_id returned by prepare_product_image."
            ) from None
        raise ToolError("Artifact query could not be safely completed") from None


@server.tool(
    name="get_product_image_file",
    description="Return the verified delivered original image as MCP image content for the host to save in its workspace; no remote request.",
)
def get_product_image_file(
    task_id: str, attempt_id: str, stage: str, revision: int, artifact_id: str
) -> dict[str, Any]:
    """Read one registered artifact by identity; never accept a client file path."""
    result = get_product_image_task(task_id, attempt_id, stage, revision, artifact_id)
    if (
        result.get("delivery_status") != "delivered"
        or result.get("file", {}).get("state") != "verified"
    ):
        raise ToolError("Delivered artifact is unavailable")
    return result


def _member_environment() -> tuple[Path, Path, ResourceBudget]:
    root = Path(os.environ["PRODUCT_IMAGE_INPUT_ROOT"]).resolve(strict=True)
    state = Path(os.environ["PRODUCT_IMAGE_STATE_DIR"]).resolve(strict=True)
    if (
        not root.is_dir()
        or not state.is_dir()
        or root.is_relative_to(state)
        or state.is_relative_to(root)
        or not (state / "tasks.sqlite").is_file()
    ):
        raise ValueError("Invalid member environment")
    return (
        root,
        state,
        ResourceBudget(
            int(os.environ["PRODUCT_IMAGE_MAX_INPUT_BYTES"]),
            int(os.environ["PRODUCT_IMAGE_MAX_PIXELS"]),
            int(os.environ["PRODUCT_IMAGE_MAX_DECODED_BYTES"]),
        ),
    )


@server.tool(
    name="review_form",
    description="Record an explicit Team Form review for a verified delivered artifact; no generation. The Host must obtain the member's decision first.",
)
def review_form(
    task_id: str, revision: int, attempt_id: str, artifact_id: str, decision: str
) -> dict[str, Any]:
    from .review import ReviewError
    from .team_member import review_form as record_review

    try:
        _, state, budget = _member_environment()
        return record_review(
            Store(state / "tasks.sqlite"),
            state,
            budget,
            task_id,
            revision,
            attempt_id,
            artifact_id,
            decision,
        )
    except (
        ArtifactReadError,
        ReviewError,
        KeyError,
        OSError,
        ValueError,
        sqlite3.Error,
    ):
        raise ToolError("Form review could not be safely recorded") from None


@server.tool(
    name="confirm_mock_inputs",
    description="Record an explicit Team decision to change Mock artwork; no generation. The Host must obtain the member's confirmation first.",
)
def confirm_mock_inputs(
    task_id: str, artifact_id: str, review_id: str, references: list[_ReferenceInput]
) -> dict[str, Any]:
    from .review import ReviewError
    from .team_member import confirm_mock_inputs as record_inputs

    try:
        root, state, budget = _member_environment()
        return record_inputs(
            Store(state / "tasks.sqlite"),
            root,
            state,
            budget,
            task_id,
            artifact_id,
            review_id,
            _local_references(root, references, "mock"),
        )
    except (
        ArtifactReadError,
        ReviewError,
        KeyError,
        OSError,
        ValueError,
        TypeError,
        sqlite3.Error,
    ):
        raise ToolError(
            "Mock input confirmation could not be safely recorded"
        ) from None


@server.tool(
    name="prepare_product_image",
    description="Prepare locally without generation or authorization. Start with stage=form, instructions, prompt and 1-6 form photos; omit task_id. No prior artifact or artwork needed. Optional artwork (0-2 designs) is not sent for Form. After submit, delivery and review_form acceptance, prepare mock with task_id, artifact_id, review_id and 1-2 artwork designs only. First artwork needs no revision decision; confirm replacements via confirm_mock_inputs. To recover, pass only task_id and recovery_revision.",
)
def prepare_product_image(
    references: Annotated[
        list[_ReferenceInput] | None, Field(examples=[_EXAMPLES[:1], _EXAMPLES])
    ] = None,
    instructions: str | None = None,
    prompt: str | None = None,
    stage: Annotated[
        Literal["form", "mock"] | None,
        Field(
            description="Start with form. Mock requires a delivered and accepted Form. Omit for recovery."
        ),
    ] = None,
    model: str = "gpt-image-2.5-sunburst",
    endpoint: str = "https://ai.t8star.org/v1/images/edits?async=true",
    grouping: str = "reverse",
    task_id: Annotated[
        str | None,
        Field(description="Omit for new Form; reuse only a server-issued task ID."),
    ] = None,
    artifact_id: str | None = None,
    review_id: str | None = None,
    structure_conflicts: list[str] | None = None,
    recovery_revision: int | None = None,
    revision_decision_id: str | None = None,
) -> dict[str, Any]:
    try:
        root = Path(os.environ["PRODUCT_IMAGE_INPUT_ROOT"]).resolve(strict=True)
        state = Path(os.environ["PRODUCT_IMAGE_STATE_DIR"]).resolve(strict=True)
        budget = ResourceBudget(
            int(os.environ["PRODUCT_IMAGE_MAX_INPUT_BYTES"]),
            int(os.environ["PRODUCT_IMAGE_MAX_PIXELS"]),
            int(os.environ["PRODUCT_IMAGE_MAX_DECODED_BYTES"]),
        )
        if (
            not root.is_dir()
            or not state.is_dir()
            or state.is_relative_to(root)
            or root.is_relative_to(state)
        ):
            raise ValueError("Invalid input and state directories")
        if recovery_revision is not None:
            if (
                not task_id
                or recovery_revision < 1
                or any(
                    x is not None
                    for x in (
                        references,
                        instructions,
                        prompt,
                        stage,
                        artifact_id,
                        review_id,
                        structure_conflicts,
                        revision_decision_id,
                    )
                )
            ):
                raise PreparationError("Recovery requires only task ID and revision")
            return read_prepare_response(
                Store(state / "tasks.sqlite"), task_id, recovery_revision
            )
        if (
            references is None
            or instructions is None
            or prompt is None
            or stage is None
        ):
            raise PreparationError(
                "Preparation requires references, instructions, prompt and stage"
            )
        references = _local_references(root, references, stage)
        if stage == "mock":
            if not task_id or not artifact_id or not review_id:
                raise PreparationError(
                    "Mock preparation requires a form artifact and review"
                )
            return prepare_mock(
                Store(state / "tasks.sqlite"),
                root,
                budget,
                task_id,
                artifact_id,
                review_id,
                references,
                prompt,
                model,
                endpoint,
                grouping,
                artifact_root=state,
                instructions=instructions,
                structure_conflicts=structure_conflicts,
                _revision_decision_id=revision_decision_id,
            )
        if stage != "form":
            raise PreparationError("Unsupported stage")
        return prepare_form(
            Store(state / "tasks.sqlite"),
            root,
            budget,
            references,
            instructions,
            prompt,
            model,
            endpoint,
            grouping,
            task_id=task_id,
            structure_conflicts=structure_conflicts,
            _revision_decision_id=revision_decision_id,
        )
    except PreparationError as error:
        raise ToolError(str(error)) from None
    except (KeyError, OSError, ValueError):
        raise ToolError("Preparation configuration or input is invalid") from None


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
