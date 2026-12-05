"""Record model turns and ERP evidence per Evaluation Set RFQ, then replay the same inputs."""

import json
import os
import re
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from agents import Model, ModelResponse, MultiProvider, Usage
from pydantic import BaseModel


REPLAY_DIRECTORY = Path(__file__).resolve().parents[1] / "evaluation" / "replay"
EVALUATION_DATE = date(2026, 12, 5)
type Channel = Literal["intake", "sales", "cost", "models"]


class ReplayError(ValueError):
    """A cache is missing or contains unusable model or tool output."""


@dataclass
class EvaluationTape:
    mode: Literal["live", "replay"]
    source: Literal["live", "synthetic"]
    outputs: dict[str, list]
    path: Path
    positions: dict[str, int] = field(default_factory=dict)

    def read(self, channel: Channel):
        position = self.positions.get(channel, 0)
        try:
            entry = self.outputs[channel][position]
        except (KeyError, IndexError) as exc:
            raise ReplayError(f"{self.path.name} has no {channel} output at position {position + 1}.") from exc
        self.positions[channel] = position + 1
        return entry

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Replacing only complete recordings preserves the previous run after a failure.
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump({"source": self.source, **self.outputs}, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            except BaseException:
                stream.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)


current_tape = ContextVar[EvaluationTape | None]("evaluation_tape", default=None)


@contextmanager
def evaluation_session(
    case_id: str, round_number: int, mode: Literal["live", "replay"], *, directory: Path | None = None,
) -> Iterator[EvaluationTape]:
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", case_id) or round_number < 1 or mode not in ("live", "replay"):
        raise ReplayError("Invalid Evaluation Set RFQ, round or mode.")
    path = (directory or REPLAY_DIRECTORY) / f"round-{round_number}" / f"{case_id}.json"
    channels = ("intake", "sales", "cost", "models")
    if mode == "replay":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReplayError(f"Could not read replay for {case_id} in Round {round_number}.") from exc
        if (not isinstance(data, dict) or data.get("source") not in ("live", "synthetic")
                or any(not isinstance(data.get(k), list) for k in channels)):
            raise ReplayError(f"Invalid recording in {path.name}.")
        tape = EvaluationTape(mode, data["source"], {k: data[k] for k in channels}, path)
    else:
        tape = EvaluationTape(mode, "live", {k: [] for k in channels}, path)
    token = current_tape.set(tape)
    try:
        yield tape
        if mode == "live":
            tape.save()
    finally:
        current_tape.reset(token)


def evaluation_date() -> date:
    return EVALUATION_DATE if current_tape.get() is not None else date.today()


def evaluation_sampling(model_name: str) -> dict[str, float]:
    if current_tape.get() is not None and model_name.startswith(("gpt-4.1", "gpt-4o")):
        return {"temperature": 0.0}
    return {}


async def capture_output[T: BaseModel](
    channel: Channel, schema: type[T], invoke: Callable[[], Awaitable[T]], *, identity: dict | None = None,
) -> T:
    tape = current_tape.get()
    if tape is not None and tape.mode == "replay":
        saved = tape.read(channel)
        return schema.model_validate({**saved, **(identity or {})})
    result = await invoke()
    if tape is not None:
        tape.outputs[channel].append(result.model_dump(mode="json"))
    return result


class EvaluationModel(Model):
    """Run the SDK tool loop normally, recording or supplying each model response."""

    def __init__(self, tape: EvaluationTape, live: Model | None):
        self.tape = tape
        self.live = live

    async def get_response(self, *args, **kwargs) -> ModelResponse:
        if self.tape.mode == "replay":
            return ModelResponse(output=self.tape.read("models"), usage=Usage(), response_id=None)
        response = await self.live.get_response(*args, **kwargs)
        self.tape.outputs["models"].append([item.model_dump(mode="json") for item in response.output])
        return response

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError("Evaluation runs use non-streaming model responses.")


def evaluation_model(model: Model | None) -> Model | str:
    name = os.getenv("CORE_AGENT_MODEL", "gpt-4.1-mini")
    tape = current_tape.get()
    if tape is None:
        return model or name
    if tape.mode == "live" and model is None:
        model = MultiProvider().get_model(name)
    return EvaluationModel(tape, model)
