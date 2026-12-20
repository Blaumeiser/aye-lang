"""Reference of the service at stage 1 (the specification after change 1; stage 0 = SPEC.md as it is)."""
from core import Service

STAGE = 1


def new_service(fake):
    return Service(STAGE, fake)
