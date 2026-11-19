from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import UUID7, BaseModel, Field, TypeAdapter


class BaseEvent(BaseModel):
    id: UUID7


class TeamsLifecycleStep(Enum):
    JOINED = 1
    ADMITTED = 2
    UNMUTED = 3
    LEAVE = 4


class TeamsLifecycleEvent(BaseEvent):
    type: Literal["teams"] = "teams"
    state: TeamsLifecycleStep


Event = Annotated[Union[TeamsLifecycleEvent], Field(discriminator="type")]
event_adapter: TypeAdapter[Event] = TypeAdapter(Event)  # type: ignore[reportArgumentType]
