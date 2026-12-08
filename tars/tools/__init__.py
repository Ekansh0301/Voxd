"""Built-in tools. `default_registry()` builds the full set the model can call."""

from tars.agent.tools import Registry
from tars.memory.store import Memory
from tars.skills.store import Skills


def default_registry(memory: Memory | None = None, skills: Skills | None = None,
                     packs: str = "auto") -> Registry:  # fmt: skip
    """Every tool the model can call. App packs load when their app is installed (packs="auto"),
    or all of them (packs="all": docs and evals, so they look the same on every machine)."""
    from tars.tools import desktop, files, forms, screen, shell, system, vision
    from tars.tools import memory as memory_tools

    reg = Registry()
    for module in (system, files, shell, desktop, screen, vision):
        module.register(reg)
    memory_tools.register(reg, memory or Memory())
    from tars import packs as _packs
    from tars.tools import (
        apps,
        ask_ai,
        code,
        context,
        documents,
        keys,
        locate,
        research,
        routines,
        site_actions,
    )

    _packs.set_mode(packs)  # before the app list is read, so it includes the same packs
    apps.register(reg, apps.AppRegistry())
    code.register(reg)
    keys.register(reg)
    context.register(reg)
    research.register(reg)
    locate.register(reg)
    routines.register(reg, skills or Skills())
    ask_ai.register(reg)
    documents.register(reg)
    site_actions.register(reg)
    forms.register(reg)
    from tars import packs as app_packs

    app_packs.set_mode(packs)
    app_packs.register_all(
        reg, packs
    )  # last: a pack's tool replaces a generic one of the same name
    return reg
