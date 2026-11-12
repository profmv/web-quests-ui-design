"""Verify Lock 0 feedback with the real quest form and a synthetic next lock."""

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from verify_flip import PASS, QUEST_URL, STAGES_URL, fixture, show_panel

SCENARIOS = (
    "empty", "retry", "success", "repeated_submit", "keyboard_focus",
    "navigation", "pending_navigation", "reduced", "preference_toggle",
    "unavailable",
)
WRONG = "feedbackfixtureincorrect"
ANSWER = "#campo-pista"
NEXT = "#aprovacao button"
FIRST_LOCK = "#trilha .trail-lock button"
LOCK_ZERO_BENCH = "#palco .type-card .type-layer"

INSTRUMENT = """available => {
  const feedback = window.feedback = {
    effects: [], announcements: [], writes: [], started: 0, outstanding: 0,
    decrypts: 0, gate: null, release: null
  };

  const setItem = Storage.prototype.setItem;
  Storage.prototype.setItem = function (key, value) {
    setItem.call(this, key, value);
    if (this === localStorage && key === 'estudio-oito:v2') {
      const state = JSON.parse(value);
      feedback.writes.push({opened: state.respostas.length, errors: state.erros[0] || 0});
    }
  };

  const {subtle} = crypto;
  const importKey = subtle.importKey;
  const decrypt = subtle.decrypt;
  subtle.importKey = function (...args) {
    feedback.started++;
    feedback.outstanding++;
    return importKey.apply(this, args);
  };
  subtle.decrypt = async function (...args) {
    feedback.decrypts++;
    try {
      await feedback.gate;
      return await decrypt.apply(this, args);
    } finally {
      feedback.outstanding--;
    }
  };

  const region = document.querySelector('#avisos');
  new MutationObserver(records => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node instanceof Element && node.matches('.toast-ok')) {
          feedback.announcements.push(node.textContent.trim());
        }
      }
    }
  }).observe(region, {childList: true});

  const animate = Element.prototype.animate;
  if (!available) {
    delete Element.prototype.animate;
    return;
  }
  Element.prototype.animate = function (...args) {
    const animation = animate.apply(this, args);
    if (this.closest('#aprovacao, #avisos .toast-ok')) {
      animation.pause();
      animation.currentTime = 0;
      const next = document.querySelector('#aprovacao button');
      feedback.effects.push({
        animation, target: this, avatar: this.matches('.comment-avatar.is-ok'),
        writes: feedback.writes.length,
        focused: document.activeElement === next,
        toast: !!region.querySelector('.toast-ok'),
        disabled: document.querySelector('#campo-pista').disabled
          && document.querySelector('#btn-abrir').disabled
      });
    }
    return animation;
  };
}"""

SNAPSHOT = """() => {
  const feedback = window.feedback;
  const state = JSON.parse(localStorage.getItem('estudio-oito:v2'));
  const answer = document.querySelector('#campo-pista');
  const inline = document.querySelector('.answer-box .callout-ok');
  const toast = document.querySelector('#avisos .toast-ok');
  const approval = document.querySelector('#aprovacao .comment-approved');
  const approvalAvatar = approval?.querySelector('.comment-avatar.is-ok');
  const effects = feedback.effects.map(({animation, target, ...atStart}) => ({
    ...atStart, connected: target.isConnected, state: animation.playState,
    opacity: animation.effect.getKeyframes().map(frame => frame.opacity ?? null),
    properties: [...new Set(animation.effect.getKeyframes().flatMap(frame =>
      Object.keys(frame).filter(key => !['offset', 'computedOffset', 'easing',
        'composite'].includes(key))))]
  }));
  const isLive = node => {
    const region = node?.closest('[aria-live], [role=status], [role=alert], [role=log]');
    return !!region && region.getAttribute('aria-live') !== 'off';
  };
  return {
    writes: feedback.writes,
    started: feedback.started,
    announcements: feedback.announcements,
    effects,
    opened: state.respostas.length,
    savedAnswer: state.respostas[0] || null,
    savedTime: Number.isFinite(state.abertas[0]),
    errors: state.erros[0] || 0,
    disabled: answer.disabled && document.querySelector('#btn-abrir').disabled,
    enabled: !answer.disabled && !document.querySelector('#btn-abrir').disabled,
    inline: inline?.textContent.trim() ?? null,
    inlineLive: isLive(inline),
    toastLive: isLive(toast),
    approval: !!approval,
    avatarOpacity: approvalAvatar ? getComputedStyle(approvalAvatar).opacity : null,
    cssCue: [approval, toast].some(node => node?.classList.contains('anim-pop')
      || node?.getAnimations({subtree: true}).some(animation => animation instanceof CSSAnimation)),
    panel: document.querySelector('#shell').dataset.painel,
    reduced: matchMedia('(prefers-reduced-motion: reduce)').matches
  };
}"""

FOCUS_READY = """() => {
  const next = document.querySelector('#aprovacao button');
  if (!next || document.activeElement !== next || !next.matches(':focus-visible')
      || getComputedStyle(next).boxShadow === 'none') return false;
  const rect = next.getBoundingClientRect();
  const canvas = document.querySelector('#area-canvas').getBoundingClientRect();
  return rect.width > 0 && rect.height > 0
    && rect.left >= Math.max(0, canvas.left) && rect.right <= Math.min(innerWidth, canvas.right)
    && rect.top >= Math.max(0, canvas.top) && rect.bottom <= Math.min(innerHeight, canvas.bottom);
}"""


def start_guest(page):
    """Start Lock 0 through the real welcome form and wait for its bench."""
    for selector, value in (("#nome-1", "Pilot"), ("#nome-2", "Partner"), ("#pin", "testpair")):
        page.locator(selector).fill(value)
    page.locator("form").filter(has=page.locator("#nome-1")).locator("button[type=submit]").click()
    page.locator("#titulo-0").wait_for(state="visible")
    page.locator(LOCK_ZERO_BENCH).first.wait_for(state="attached")
    show_panel(page, "direita")
    page.locator(ANSWER).wait_for(state="visible")
    page.evaluate("document.fonts.ready.then(() => true)")


def submit(page, answer):
    field = page.locator(ANSWER)
    field.fill(answer)
    field.press("Enter")


def wait_condition(page, predicate):
    """Allow transitions to settle while reporting an unmet condition as an assertion."""
    try:
        page.wait_for_function(predicate, timeout=1500)
        return True
    except PlaywrightTimeout:
        return False


def wait_for_success(page):
    page.locator(NEXT).wait_for(state="attached")
    page.wait_for_function("window.feedback.outstanding === 0")
    return page.evaluate(SNAPSHOT)


def one_cue(state):
    effects = state["effects"]
    if len(effects) != 1 or state["cssCue"]:
        return False
    effect = effects[0]
    values = effect["opacity"]
    return (
        effect["avatar"] and effect["connected"] and effect["state"] == "paused"
        and effect["properties"] == ["opacity"] and len(values) >= 2
        and values[0] is not None and 0 <= float(values[0]) < 1
        and values[-1] is not None and float(values[-1]) == 1
    )


def success_checks(checks, state, static=False, writes=1, errors=0):
    checks["progress_written_once"] = (
        state["writes"][-1:] == [{"opened": 1, "errors": errors}]
        and len(state["writes"]) == writes and state["opened"] == 1
        and state["savedAnswer"] == PASS and state["savedTime"]
    )
    checks["approval_and_disabled_form"] = state["approval"] and state["disabled"]
    checks["single_live_success_announcement"] = (
        state["announcements"] == ["Fechadura 0 aberta."] and state["toastLive"]
        and state["inline"] == "Fechadura aberta." and not state["inlineLive"]
    )
    if static:
        checks["static_approval_without_motion"] = (
            not state["effects"] and not state["cssCue"] and state["avatarOpacity"] == "1"
        )
    else:
        checks["single_opacity_cue_on_approval_avatar"] = one_cue(state)
        checks["progress_and_focus_committed_before_cue"] = (
            len(state["effects"]) == 1 and state["effects"][0]["writes"] == writes
            and state["effects"][0]["disabled"] and state["effects"][0]["toast"]
            and state["effects"][0]["focused"]
        )


def gate_requests(page, repeated=False):
    page.locator(ANSWER).fill(PASS)
    page.evaluate("""repeated => {
      const feedback = window.feedback;
      feedback.gate = new Promise(resolve => { feedback.release = resolve; });
      const form = document.querySelector('#form-pista');
      form.requestSubmit();
      if (repeated) form.requestSubmit();
    }""", repeated)
    page.wait_for_function("window.feedback.decrypts > 0")


def release_requests(page):
    page.evaluate("""() => {
      const feedback = window.feedback;
      feedback.gate = null;
      feedback.release();
    }""")
    page.wait_for_function("window.feedback.outstanding === 0")


def exercise(page, scenario, checks, detail):
    if scenario == "empty":
        submit(page, " ")
        page.locator("#pista-retorno .callout-warn").wait_for(state="visible")
        state = detail["after_empty"] = page.evaluate(SNAPSHOT)
        checks["empty_prompt_is_live"] = page.locator("#pista-retorno[role=status]").is_visible()
        checks["empty_keeps_form_without_write_or_effect"] = (
            state["enabled"] and not state["writes"] and state["opened"] == 0
            and state["started"] == 0 and not state["effects"] and not state["announcements"]
        )
        return

    if scenario == "retry":
        submit(page, WRONG)
        page.locator("#pista-retorno .callout-bad").wait_for(state="visible")
        state = detail["after_retry"] = page.evaluate(SNAPSHOT)
        selection = page.locator(ANSWER).evaluate(
            "input => [input.selectionStart, input.selectionEnd, input === document.activeElement]"
        )
        checks["retry_selects_clue_and_keeps_form_enabled"] = (
            selection == [0, len(WRONG), True] and state["enabled"]
        )
        checks["retry_writes_one_error_without_success"] = (
            state["writes"] == [{"opened": 0, "errors": 1}] and state["opened"] == 0
            and not state["effects"] and not state["announcements"] and not state["approval"]
        )

    if scenario == "pending_navigation":
        gate_requests(page)
        show_panel(page, "esquerda")
        page.locator(FIRST_LOCK).first.click()
        page.locator("#titulo-0").wait_for(state="visible")
        page.locator(LOCK_ZERO_BENCH).first.wait_for(state="attached")
        release_requests(page)
        state = detail["after_reentry"] = page.evaluate(SNAPSHOT)
        checks["stale_submit_cannot_change_reentered_lock"] = (
            state["opened"] == 0 and state["enabled"] and not state["effects"]
            and not state["announcements"] and not state["approval"]
            and all(write["opened"] == 0 for write in state["writes"])
        )
        return

    if scenario == "repeated_submit":
        gate_requests(page, repeated=True)
        checks["one_request_started_while_busy"] = page.evaluate("window.feedback.started === 1")
        release_requests(page)
    else:
        submit(page, PASS)

    state = detail["after_success"] = wait_for_success(page)
    success_checks(
        checks, state, static=scenario in ("reduced", "unavailable"),
        writes=2 if scenario == "retry" else 1, errors=1 if scenario == "retry" else 0,
    )

    if scenario == "keyboard_focus":
        checks["canvas_shown_and_next_keyboard_focus_in_view"] = (
            state["panel"] == "canvas" and wait_condition(page, FOCUS_READY)
        )
    elif scenario == "repeated_submit":
        page.locator("#form-pista").evaluate("form => form.requestSubmit()")
        page.wait_for_function("window.feedback.outstanding === 0")
        after = detail["after_solved_submit"] = page.evaluate(SNAPSHOT)
        checks["solved_form_cannot_restart_or_repeat_feedback"] = (
            after["started"] == 1 and after["writes"] == [{"opened": 1, "errors": 0}]
            and after["announcements"] == ["Fechadura 0 aberta."] and len(after["effects"]) == 1
        )
    elif scenario == "navigation":
        show_panel(page, "canvas")
        page.locator(NEXT).press("Enter")
        page.locator("#titulo-1").wait_for(state="visible")
        after = detail["after_next"] = page.evaluate(SNAPSHOT)
        checks["next_works_during_cue_and_cancels_detached_effect"] = (
            after["opened"] == 1 and len(after["effects"]) == 1
            and not after["effects"][0]["connected"] and after["effects"][0]["state"] == "idle"
        )
        show_panel(page, "esquerda")
        page.locator(FIRST_LOCK).first.click()
        page.locator(NEXT).wait_for(state="attached")
        reopened = detail["after_reopen"] = page.evaluate(SNAPSHOT)
        checks["reopen_solved_preserves_approval_without_replay"] = (
            reopened["approval"] and reopened["disabled"] and reopened["opened"] == 1
            and len(reopened["effects"]) == len(after["effects"]) and not reopened["cssCue"]
            and reopened["announcements"] == after["announcements"]
        )
    elif scenario == "preference_toggle":
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_function("matchMedia('(prefers-reduced-motion: reduce)').matches")
        stopped = wait_condition(page, """window.feedback.effects.every(({animation}) =>
            animation.playState === 'idle')""")
        after = detail["after_toggle"] = page.evaluate(SNAPSHOT)
        checks["preference_change_cancels_cue_and_keeps_approval"] = (
            stopped and len(after["effects"]) == 1 and after["reduced"]
            and after["avatarOpacity"] == "1" and after["approval"] and after["opened"] == 1
        )
    elif scenario == "success":
        page.evaluate("""window.feedback.effects.forEach(({animation}) => animation.play())""")
        settled = wait_condition(page, """window.feedback.effects.every(({animation}) =>
            animation.playState === 'finished')""")
        after = detail["after_settle"] = page.evaluate(SNAPSHOT)
        checks["cue_finishes_at_static_appearance"] = (
            settled and len(after["effects"]) == 1 and after["avatarOpacity"] == "1"
        )
    elif scenario == "unavailable":
        checks["animation_api_is_unavailable"] = page.evaluate("typeof Element.prototype.animate === 'undefined'")
    elif scenario == "reduced":
        checks["reduced_motion_is_active"] = state["reduced"]


def run_case(browser, stages, width, scenario):
    """Record assertion results separately from browser and harness errors."""
    page = browser.new_page(
        viewport={"width": width, "height": 900},
        reduced_motion="reduce" if scenario == "reduced" else "no-preference",
    )
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(30000)
    errors, checks, detail = [], {}, {}
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("requestfailed", lambda request: errors.append(f"{request.url} {request.failure}"))
    page.on("response", lambda response: errors.append(f"{response.status} {response.url}")
            if response.status >= 400 else None)
    page.route(STAGES_URL, lambda route: route.fulfill(json=stages))
    try:
        response = page.goto(QUEST_URL, wait_until="domcontentloaded")
        checks["http"] = bool(response and response.status == 200)
        start_guest(page)
        page.evaluate(INSTRUMENT, scenario != "unavailable")
        exercise(page, scenario, checks, detail)
    except Exception as error:
        checks["execution"] = False
        detail["execution_error"] = str(error)
    finally:
        page.close()
    checks["browser_errors"] = not errors
    return {"width": width, "scenario": scenario, "checks": checks, "detail": detail, "errors": errors}


def run_feedback(browser):
    """Exercise the same fixture at mobile, compact, and desktop widths."""
    stages = fixture(browser)
    return [run_case(browser, stages, width, scenario)
            for width in (320, 882, 1440) for scenario in SCENARIOS]
