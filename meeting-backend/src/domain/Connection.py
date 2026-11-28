from dataclasses import dataclass, field

from fastapi import WebSocket

from adapters.WebSocketOutput import WebSocketOutput
from domain.Session import Session


@dataclass
class Connection:
    ws: WebSocket
    session: Session = field(init=False)

    def __post_init__(self):
        self.session = Session(output=WebSocketOutput(self.ws))
