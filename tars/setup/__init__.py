"""`tars setup`: install what TARS needs, step by step, asking before each one.

    tars setup --dry-run      show every step and what it would do, change nothing
    tars setup                do the missing steps, asking before each
    tars setup --yes          don't ask (optional steps are skipped unless named with --only)
    tars setup --only models server-config

Steps that are already done are skipped, so it is safe to run again. Nothing outside TARS's own
folders changes without a question, and each step says how to undo it.
"""

from collections.abc import Callable

from tars import hardware
from tars.setup.steps import Ctx, Step, build


def _ask(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def run(profile: str = "", assume_yes: bool = False, dry_run: bool = False, only: list[str] | None = None,
        ctx: Ctx | None = None, ask: Callable[[str, bool], bool] = _ask, out: Callable[[str], None] = print) -> int:  # fmt: skip
    """Returns 0 when every step that was run succeeded, 1 otherwise."""
    if only:
        known = {s.name for s in build()}
        if unknown := [n for n in only if n not in known]:
            out(f"No such step: {', '.join(unknown)}. The steps are: {', '.join(sorted(known))}")
            return 2
    if profile not in ("", "auto") and profile not in hardware.profiles():
        out(f"No such profile: {profile}. The profiles are: {', '.join(hardware.profiles())}")
        return 2
    if ctx is None:
        hw = hardware.detect()
        name = hardware.choose(hw, profile) if profile not in ("", "auto") else hardware.current(hw)
        ctx = Ctx(hw, name, hardware.profiles()[name], log=out)
    out(f"This computer: {ctx.hw.describe()}")
    note = (
        "measured"
        if ctx.profile.get("measured")
        else "estimated, not measured on this kind of hardware yet"
    )
    out(f"Profile: {ctx.profile_name} ({note}): {ctx.profile.get('description', '')}")
    if ctx.hw.gpu_error:
        out(
            f"\n! The GPU isn't usable yet: {ctx.hw.gpu_error}\n  Fix that first (a reboot after a driver update usually does it), then run setup again."
        )
    steps: list[Step] = [s for s in build() if s.applies(ctx) and (not only or s.name in only)]
    failed: list[str] = []
    for step in steps:
        out(f"\n{step.title}: {step.why.replace('{profile}', ctx.profile_name)}")
        try:
            if step.done(ctx):
                out("  ✓ already done")
                continue
            for line in step.plan(ctx):
                out(f"  - {line}")
        except Exception as e:  # e.g. no network to look up a size
            out(f"  ! couldn't plan this step: {type(e).__name__}: {e}")
            failed.append(step.name)
            continue
        if dry_run:
            continue
        if step.optional and assume_yes and not only:
            out("  (optional: skipped; name it with --only to do it)")
            continue
        if not ask(f"  {'This changes your system. ' if step.system else ''}Do it?", assume_yes):
            out("  skipped")
            continue
        try:
            step.do(ctx)
            out("  ✓ done")
        except Exception as e:
            out(f"  ✗ failed: {type(e).__name__}: {e}")
            failed.append(step.name)
    if dry_run:
        out("\nDry run: nothing was changed.")
        return 0
    out("\n" + ("Some steps failed: " + ", ".join(failed) if failed else "Setup finished."))
    out("Run `tars doctor` to check everything, then `tars` to start.")
    return 1 if failed else 0


__all__ = ["run", "Ctx", "build"]
