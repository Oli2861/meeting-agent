from dataclasses import dataclass, field
from fastapi import WebSocket

from domain.Session import Session


@dataclass
class Connection:
    ws: WebSocket
    session: Session = field(default_factory=Session)
