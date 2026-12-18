import contextlib
import dataclasses
from collections.abc import Callable, Generator
from contextvars import ContextVar
from typing import Self

from rich import filesize
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    ProgressColumn,
    SpinnerColumn,
    Task,
    TextColumn,
    TimeRemainingColumn,
)
from rich.table import Column
from rich.text import Text

from bunkr.logger import CONSOLE

_progress: ContextVar[Progress] = ContextVar("_progress")


class UploadSpeedColumn(ProgressColumn):
    def render(self, task: Task) -> Text:
        # A small file can fit in the socket buffer before the server responds.
        elapsed = task.elapsed or 0
        if task.finished or elapsed < 0.5 or not task.completed:
            return Text("?", style="progress.data.speed")
        return Text(f"{filesize.decimal(task.completed / elapsed)}/s", style="progress.data.speed")


@contextlib.contextmanager
def new_progress() -> Generator[None]:
    uploads = Progress(
        SpinnerColumn(),
        TextColumn(
            "{task.description}",
            markup=False,
            table_column=Column(max_width=max(12, CONSOLE.width // 3), no_wrap=True),
        ),
        BarColumn(bar_width=None),
        "[progress.percentage]{task.percentage:>6.2f}%",
        "━",
        DownloadColumn(),
        "━",
        UploadSpeedColumn(),
        "━",
        TimeRemainingColumn(),
        console=CONSOLE,
        disable=not CONSOLE.is_interactive,
        expand=True,
        transient=True,
    )
    token = _progress.set(uploads)
    try:
        with uploads:
            yield
    finally:
        _progress.reset(token)


@dataclasses.dataclass(slots=True)
class ProgressHook:
    advance: Callable[[int], None]
    done: Callable[[], None]

    _done: bool = dataclasses.field(init=False, default=False)

    def __enter__(self) -> Self:
        if self._done:
            raise RuntimeError
        return self

    def __exit__(self, *_) -> None:
        if self._done:
            raise RuntimeError
        self.done()
        self._done = True


def new_upload(file_name: str, file_size: int) -> ProgressHook:
    progress = _progress.get()
    task_id = progress.add_task(file_name, total=file_size)

    def advance(amount: int = 1) -> None:
        progress.advance(task_id, amount)

    def on_exit() -> None:
        progress.remove_task(task_id)

    return ProgressHook(advance, on_exit)
