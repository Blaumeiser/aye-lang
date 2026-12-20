"""Reference of the service at stage 0 (the specification after change 0; stage 0 = SPEC.md as it is)."""
from core import Service

STAGE = 0


def new_service(fake):
    return Service(STAGE, fake)
