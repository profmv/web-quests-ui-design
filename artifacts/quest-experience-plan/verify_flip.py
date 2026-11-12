"""Verify the reading-order bench in the live quest shell with a synthetic Lock 1."""

from urllib.parse import urljoin

QUEST_URL = "http://127.0.0.1:8080/quest/"
STAGES_URL = urljoin(QUEST_URL, "etapas.json")
LIST = ".order-list"
PASS = "flipbrowserfixture"
INITIAL = "ABCDEFG"
SCENARIOS = ("pointer", "keyboard", "endpoints", "rapid", "navigation",
             "reduced", "preference_toggle", "unavailable")

INSTRUMENT = """available => {
  window.flipEffects = [];
  const animate = Element.prototype.animate;
  if (!available) {
    delete Element.prototype.animate;
    return;
  }
  Element.prototype.animate = function (...args) {
    const effect = animate.apply(this, args);
    if (this.matches('.order-item')) {
      effect.pause();
      effect.currentTime = 0;
      window.flipEffects.push({id: this.dataset.id, target: this, effect});
    }
    return effect;
  };
}"""

SNAPSHOT = """() => {
  const list = document.querySelector('.order-list');
  const anchor = list.getBoundingClientRect();
  const rows = [...list.children];
  const focused = document.activeElement;
  const saved = JSON.parse(localStorage.getItem('estudio-oito:v2'));
  const rects = {};
  const layout = {};
  for (const row of rows) {
    const rect = row.getBoundingClientRect();
    const css = getComputedStyle(row).transform;
    const matrix = new DOMMatrix(css === 'none' ? undefined : css);
    rects[row.dataset.id] = [rect.left - anchor.left, rect.top - anchor.top];
    layout[row.dataset.id] = [rects[row.dataset.id][0] - matrix.m41,
                              rects[row.dataset.id][1] - matrix.m42];
  }
  return {
    order: rows.map(row => row.dataset.id).join(''),
    semantic: list.tagName === 'OL' && rows.every(row => row.tagName === 'LI'),
    clue: document.querySelector('#propriedades .export-box code').textContent,
    saved: saved.rascunhos['1'].ordem.join(''),
    progress: saved.respostas.length,
    positions: rows.map(row => Number(row.querySelector('.order-pos').textContent)),
    markers: [...document.querySelectorAll('[data-elemento]')].map(node =>
      [node.dataset.elemento, Number(node.querySelector('.read-order').textContent)]),
    disabled: rows.flatMap(row => [...row.querySelectorAll('button:disabled')].map(b =>
      row.dataset.id + ':' + (b.classList.contains('up') ? 'up' : 'down'))),
    focus: focused.closest('.order-item') && !focused.disabled
      ? focused.closest('.order-item').dataset.id + ':' +
        (focused.classList.contains('up') ? 'up' : 'down') : null,
    focusVisible: focused.matches(':focus-visible'),
    announcements: [...document.querySelectorAll('#propriedades [role=status]')]
      .map(node => node.textContent).filter(Boolean),
    active: window.flipEffects.filter(({effect}) =>
      ['running', 'paused'].includes(effect.playState)).map(({id, target}) =>
      ({id, current: list.contains(target)})),
    starts: window.flipEffects.length,
    rects,
    layout,
  };
}"""


def fixture(browser):
    """Use the public manifest and production crypto to build an isolated learner fixture."""
    page = browser.new_page()
    try:
        page.goto(QUEST_URL)
        return page.evaluate("""async pass => {
          const {cifrarTexto, decifrarBloco} = await import('./assets/js/crypto.js');
          const data = await fetch('etapas.json').then(response => response.json());
          const first = await decifrarBloco(data.etapas[0], '', data.iteracoes);
          const labels = ['Categoria', 'Evento', 'Resumo', 'Detalhes', 'Inscricao',
                          'Mais informacoes', 'Destaque'];
          const areas = ['tag', 'titulo', 'sub', 'meta', 'botao', 'botao', 'tag'];
          const bancada = {tipo: 'leitura', elementos: labels.map((rotulo, i) => ({
            id: 'ABCDEFG'[i], rotulo, area: areas[i], texto: rotulo, tamanho: 16 + i,
            peso: 600, cor: '#121212', fundo: '#ffffff'
          }))};
          data.etapas[1] = {
            ...data.etapas[1],
            ...await cifrarTexto(JSON.stringify({...first, titulo: 'Ordem de leitura',
                                                  bancada}), pass, data.iteracoes)
          };
          return data;
        }""", PASS)
    finally:
        page.close()


def show_panel(page, panel):
    tab = page.locator(f".mobile-tabs [data-painel={panel}]")
    if tab.is_visible():
        tab.click()


def wait_for_bench(page):
    page.locator(f"{LIST} li").first.wait_for(state="attached")
    show_panel(page, "direita")
    page.locator(LIST).wait_for(state="visible")
    page.evaluate("document.fonts.ready.then(() => true)")


def control(page, ident, direction):
    return page.locator(f'{LIST} [data-id="{ident}"] .{direction}')


def matches_order(state, order):
    return (
        state["semantic"] and state["order"] == state["clue"] == state["saved"] == order
        and state["progress"] == 1 and state["positions"] == list(range(1, len(order) + 1))
        and dict(state["markers"]) == {key: index for index, key in enumerate(order, 1)}
        and state["disabled"] == [f"{order[0]}:up", f"{order[-1]}:down"]
    )


def geometry_error(actual, expected):
    return max(abs(a - b) for key in expected for a, b in zip(actual[key], expected[key]))


def settle(page):
    page.evaluate("window.flipEffects.forEach(({effect}) => { if (effect.playState === 'paused') effect.play(); })")
    page.wait_for_function("""window.flipEffects.every(({effect}) =>
        ['finished', 'idle'].includes(effect.playState))""")
    return page.evaluate(SNAPSHOT)


def run_case(browser, stages, width, scenario):
    page = browser.new_page(viewport={"width": width, "height": 900},
                            reduced_motion="reduce" if scenario == "reduced" else "no-preference")
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(30000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("requestfailed", lambda request: errors.append(f"{request.url} {request.failure}"))
    page.on("response", lambda response: errors.append(f"{response.status} {response.url}")
            if response.status >= 400 else None)
    page.route(STAGES_URL, lambda route: route.fulfill(json=stages))
    page.add_init_script(f"({INSTRUMENT})({str(scenario != 'unavailable').lower()});")
    page.add_init_script(f"""if (!localStorage.getItem('estudio-oito:v2')) {{
      localStorage.setItem('estudio-oito:v2', JSON.stringify({{
        v: 2, team: ['Pilot', 'Partner'], startedAt: Date.now(), respostas: ['{PASS}']
      }}));
    }}""")

    checks, detail = {}, {}
    try:
        response = page.goto(QUEST_URL, wait_until="domcontentloaded")
        checks["http"] = response.status == 200
        wait_for_bench(page)
        before = page.evaluate(SNAPSHOT)
        checks["initial_state"] = matches_order(before, INITIAL) and before["starts"] == 0
        btn = control(page, "B", "down")
        if scenario in ("keyboard", "endpoints", "rapid"):
            btn.focus()
            page.keyboard.press("Enter")
        else:
            btn.click()
        moved = page.evaluate(SNAPSHOT)
        order = "ACBDEFG"
        checks["committed_order_clue_and_draft"] = matches_order(moved, order)
        checks["same_row_focus"] = moved["focus"] == "B:down"
        checks["one_reorder_announcement"] = len(moved["announcements"]) == 1 and "B" in moved["announcements"][0] and "3" in moved["announcements"][0]
        detail["first_start_error_css_px"] = geometry_error(moved["rects"], before["rects"])
        if scenario in ("reduced", "unavailable"):
            checks["immediate_without_animation"] = moved["starts"] == 0 and geometry_error(moved["rects"], moved["layout"]) <= 1
        else:
            checks["only_swapped_rows_animated_on_current_nodes"] = moved["starts"] == 2 and sorted(
                (row["id"], row["current"]) for row in moved["active"]
            ) == [("B", True), ("C", True)]
            checks["starts_from_previous_visual_position"] = detail["first_start_error_css_px"] <= 1

        if scenario == "keyboard":
            checks["keyboard_focus_visible"] = moved["focusVisible"]
        elif scenario == "endpoints":
            settle(page)
            control(page, "B", "up").focus()
            page.keyboard.press("Enter")
            page.keyboard.press("Enter")
            at_top = page.evaluate(SNAPSHOT)
            checks["top_has_enabled_fallback"] = matches_order(at_top, "BACDEFG") and at_top["focus"] == "B:down" and at_top["focusVisible"]
            settle(page)
            control(page, "F", "down").focus()
            page.keyboard.press("Enter")
            order = "BACDEGF"
            at_bottom = page.evaluate(SNAPSHOT)
            checks["bottom_has_enabled_fallback"] = matches_order(at_bottom, order) and at_bottom["focus"] == "F:up" and at_bottom["focusVisible"]
        elif scenario == "rapid":
            page.evaluate("window.flipEffects.forEach(({effect}) => { effect.currentTime = 75; })")
            mid = page.evaluate(SNAPSHOT)
            page.keyboard.press("Enter")
            order = "ACDBEFG"
            retargeted = page.evaluate(SNAPSHOT)
            detail["retarget_error_css_px"] = geometry_error(retargeted["rects"], mid["rects"])
            checks["rapid_state_focus_and_retarget"] = (
                matches_order(retargeted, order) and retargeted["focus"] == "B:down"
                and detail["retarget_error_css_px"] <= 1
            )
            checks["old_animations_canceled"] = page.evaluate("""window.flipEffects.length > 2 &&
                window.flipEffects.slice(0, 2).every(({effect, target}) =>
                  effect.playState === 'idle' && !target.isConnected)""")
        elif scenario == "navigation":
            show_panel(page, "esquerda")
            page.locator("#trilha .trail-lock button").first.click()
            page.locator(LIST).wait_for(state="detached")
            checks["navigation_cancels_detached_effects"] = page.evaluate("""window.flipEffects.length === 2 &&
                window.flipEffects.every(({effect, target}) =>
                  effect.playState === 'idle' && !target.isConnected)""")
            show_panel(page, "esquerda")
            page.locator("#trilha .trail-lock button").nth(1).click()
            wait_for_bench(page)
            checks["navigation_preserves_order"] = matches_order(page.evaluate(SNAPSHOT), order)
        elif scenario == "preference_toggle":
            page.emulate_media(reduced_motion="reduce")
            page.wait_for_function("matchMedia('(prefers-reduced-motion: reduce)').matches")
            page.wait_for_function("""window.flipEffects.every(({effect}) =>
                effect.playState === 'idle')""", timeout=2000)
            checks["toggle_cancels_active_effects"] = moved["starts"] == 2 and not page.evaluate(SNAPSHOT)["active"]
            control(page, "B", "down").click()
            order = "ACDBEFG"
            after_toggle = page.evaluate(SNAPSHOT)
            checks["toggle_keeps_next_move_static"] = matches_order(after_toggle, order) and after_toggle["starts"] == moved["starts"]
            page.emulate_media(reduced_motion="no-preference")
            page.wait_for_function("!matchMedia('(prefers-reduced-motion: reduce)').matches")
            control(page, "B", "up").click()
            order = "ACBDEFG"
            resumed = page.evaluate(SNAPSHOT)
            checks["motion_resumes_when_allowed"] = matches_order(resumed, order) and resumed["starts"] == after_toggle["starts"] + 2

        settled = settle(page)
        detail["settled_error_css_px"] = geometry_error(settled["rects"], settled["layout"])
        checks["settled_geometry_and_no_effects"] = detail["settled_error_css_px"] <= 1 and not settled["active"] and page.locator(LIST).evaluate(
            "list => [...list.children].every(row => row.getAnimations().length === 0)"
        )
        if scenario == "pointer":
            page.locator("#propriedades .export-box button").click()
            checks["clue_transfer"] = page.locator("#campo-pista").input_value() == order
        page.reload(wait_until="domcontentloaded")
        wait_for_bench(page)
        reloaded = page.evaluate(SNAPSHOT)
        checks["reload_preserves_final_state_without_replaying_motion"] = matches_order(reloaded, order) and reloaded["starts"] == 0
    except Exception as error:
        checks["execution"] = False
        errors.append(str(error))
    finally:
        page.close()
    checks["browser_errors"] = not errors
    return {"width": width, "scenario": scenario, "checks": checks, "detail": detail, "errors": errors}


def run_flip(browser):
    """Run each scenario at narrow, medium and desktop viewport widths."""
    stages = fixture(browser)
    return [run_case(browser, stages, width, scenario)
            for width in (320, 882, 1440) for scenario in SCENARIOS]
