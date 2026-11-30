'use strict'
;(() => {
  const $ = (id) => document.getElementById(id)
  const dom = (tag, className, text) => {
    const node = document.createElement(tag)
    if (className) {
      node.className = className
    }
    if (text !== undefined) {
      node.textContent = String(text)
    }
    return node
  }
  const labels = { codex: 'Codex', claude: 'Claude Code', zcode: 'ZCode', opencode: 'OpenCode' }
  const kinds = { skill: 'Skill', mcp: 'MCP', plugin: '插件', instruction: '指令文件' }
  const phases = {
    sequence: '顺序执行',
    sequential: '顺序执行',
    serial: '顺序执行',
    discussion: '群组讨论',
    loop: '循环工作流',
    single: '执行任务'
  }
  const statusLabels = {
    running: '运行中',
    ready: '就绪',
    paused: '已暂停',
    stopped: '已停止',
    cancelled: '已停止',
    completed: '已完成',
    needs_review: '待人工复核',
    failed: '执行失败'
  }
  const state = { bots: [], capabilities: {}, workflows: [], runs: [] }
  let selectedFlow = '',
    selectedRun = '',
    selectedBot = '',
    selectedView = 'workflows',
    resources = []
  let chatBot = '',
    chatRun = '',
    chatVersion = 0,
    chatLauncher = null
  const sending = new Set(),
    stepping = new Set(),
    stopping = new Set(),
    auto = new Set()
  const draftKey = (id, run) => `${id}@${run || ''}`
  const paths = {
    bot: (id) => `/api/bots/${encodeURIComponent(id)}`,
    run: (id) => `/api/runs/${encodeURIComponent(id)}`,
    flow: (id) => `/api/workflows/${encodeURIComponent(id)}`
  }
  const botById = (id) => state.bots.find((b) => b.id === id)
  const findFlow = () => state.workflows.find((w) => w.id === selectedFlow)
  const findRun = (id = selectedRun) => state.runs.find((r) => r.id === id)
  const botLabel = (id) => botById(id)?.name || id || '系统'
  const canRun = (run) => !!run && ['running', 'ready', 'paused'].includes(run.status)
  function feedback(element, message = '', failed = false) {
    const node = $(element)
    node.textContent = message
    node.classList.toggle('error', failed)
  }
  function notice(message) {
    $('notice').textContent = message || ''
    $('notice').hidden = !message
  }
  const upsert = (list, item) => {
    const i = list.findIndex((x) => x.id === item.id)
    if (i === -1) {
      list.unshift(item)
    } else {
      list[i] = item
    }
  }
  async function api(path, body) {
    const opts = {
      headers: { Accept: 'application/json' },
      credentials: 'same-origin',
      cache: 'no-store'
    }
    if (body !== undefined) {
      opts.method = 'POST'
      opts.headers['Content-Type'] = 'application/json'
      opts.body = JSON.stringify(body)
    }
    const response = await fetch(path, opts)
    let parsed
    try {
      parsed = await response.json()
    } catch {
      throw new Error(
        `工作台服务返回了无效响应（HTTP ${response.status}）。请确认本地服务仍在运行。`
      )
    }
    if (!response.ok || parsed.error) {
      throw Error(
        typeof parsed.error === 'string' ? parsed.error : '请求失败（HTTP ' + response.status + '）'
      )
    }
    return parsed
  }
  function selectOptions(node, rows, selected, placeholder) {
    const items = rows.map(([value, label]) => new Option(label, value))
    if (!rows.length || placeholder) {
      items.unshift(new Option(placeholder || '暂无记录', ''))
    }
    node.replaceChildren(...items)
    node.value = selected || ''
  }
  function view(name) {
    selectedView = name
    const flows = name === 'workflows'
    $('workflow-view').hidden = !flows
    $('bots-view').hidden = flows
    $('page-title').textContent = flows ? '工作流' : '我的 Bot'
    $('page-description').textContent = flows
      ? '描述协作方式，查看每个 Bot 如何传递任务。'
      : '为不同角色配置自己的 Agent、指令和工具。'
    ;['workflows', 'bots'].forEach((s) => {
      const n = $(`nav-${s}`)
      const isCurrent = s === name
      n.classList.toggle('selected', isCurrent)
      if (isCurrent) {
        n.setAttribute('aria-current', 'page')
      } else {
        n.removeAttribute('aria-current')
      }
    })
  }
  function renderExamples() {
    const n = $('examples')
    n.replaceChildren()
    if (!state.bots.length) {
      const action = dom('button', 'example', '创建第一个 Bot')
      action.type = 'button'
      action.onclick = () => {
        view('bots')
        editBot('')
        $('bot-name').focus()
      }
      n.append(action)
      return
    }
    const [a, b] = state.bots.map((x) => x.name)
    const examples = [['顺序', b ? `先让 ${a} 编写方案，再让 ${b} 审核` : `让 ${a} 编写方案`]]
    if (b) {
      examples.push(
        ['讨论', a + ' 和 ' + b + ' 讨论 2 轮'],
        ['返工循环', '让 ' + a + ' 和 ' + b + ' 循环修改，最多 3 轮，直到审核通过']
      )
    }
    for (const [kind, text] of examples) {
      const btn = dom('button', 'example', `${kind}示例`)
      btn.type = 'button'
      btn.onclick = () => {
        $('draft-text').value = text
        $('draft-text').focus()
      }
      n.append(btn)
    }
  }
  function renderControls() {
    const run = findRun(),
      flow = findFlow(),
      active = canRun(run),
      busy = stepping.has(selectedRun),
      stopped = stopping.has(selectedRun)
    if (chatBot) {
      $('forward-wrap').hidden = !chatRun || !canRun(findRun(chatRun))
      if ($('forward-wrap').hidden) {
        $('forward').checked = false
      }
    }
    $('run-submit').disabled = !flow || $('run-form').dataset.busy === '1'
    $('draft-submit').disabled = !state.bots.length || $('draft-form').dataset.busy === '1'
    $('step').disabled = !active || busy || stopped || auto.has(selectedRun)
    $('continue').disabled = !active || busy || stopped || auto.has(selectedRun)
    $('stop').disabled = !active || stopped
    $('continue').textContent = auto.has(selectedRun) ? '自动执行中…' : '自动继续'
    $('step').textContent = busy && !auto.has(selectedRun) ? '等待 Bot 回复…' : '执行下一步'
    $('stop').textContent = stopped ? '正在停止…' : '停止运行'
  }
  function renderFlow() {
    if (!state.workflows.some((w) => w.id === selectedFlow)) {
      selectedFlow = state.workflows[0]?.id || ''
    }
    selectOptions(
      $('workflow-picker'),
      state.workflows.map((w) => [w.id, w.title || w.source || '工作流']),
      selectedFlow
    )
    const flow = findFlow()
    $('workflow-picker').disabled = !flow
    const runs = state.runs.filter((r) => r.workflow_id === selectedFlow)
    if (!runs.some((r) => r.id === selectedRun)) {
      selectedRun = runs[0]?.id || ''
    }
    selectOptions(
      $('run-picker'),
      runs.map((r) => [r.id, `${r.task || '运行'} · ${statusLabels[r.status] || r.status}`]),
      selectedRun
    )
    $('run-picker').disabled = !runs.length
    $('flow-source').textContent = flow
      ? flow.source
      : '生成工作流后，这里会展示 Bot 节点、执行顺序和循环关系。'
    $('stage-list').replaceChildren()
    if (flow) {
      if (flow.max_calls) {
        $('stage-list').append(
          dom(
            'div',
            'stage-detail',
            '此流程最多 ' + flow.max_calls + ' 次 Bot 调用。点击节点可与对应 Bot 私聊。'
          )
        )
      }
      ;(flow.stages || []).forEach((s, i) => {
        const text = (s.instruction || '') + (s.stop_token ? ` · 结束信号：${s.stop_token}` : '')
        if (text) {
          $('stage-list').append(
            dom('div', 'stage-detail', String(i + 1).padStart(2, '0') + ' · ' + text)
          )
        }
      })
    }
    drawGraph(flow)
    renderRun()
  }
  const NS = 'http://www.w3.org/2000/svg'
  function svg(tag, attrs, text) {
    const n = document.createElementNS(NS, tag)
    for (const [k, v] of Object.entries(attrs || {})) {
      n.setAttribute(k, String(v))
    }
    if (text !== undefined) {
      n.textContent = text
    }
    return n
  }
  function drawGraph(flow) {
    const target = $('graph')
    target.replaceChildren()
    if (!flow?.nodes?.length) {
      target.append(dom('p', 'empty', '尚无工作流图。'))
      return
    }
    const positions = new Map(),
      rows = new Map()
    flow.nodes.forEach((node) => {
      const row = Number.isInteger(node.stage) ? node.stage : 0
      if (!rows.has(row)) {
        rows.set(row, [])
      }
      rows.get(row).push(node)
    })
    const rowKeys = [...rows.keys()].sort((a, b) => a - b),
      boxW = 152,
      boxH = 48,
      stepX = 207,
      stepY = 128,
      left = 20
    const width = Math.max(
      255,
      left * 2 + boxW + (Math.max(...[...rows.values()].map((r) => r.length)) - 1) * stepX
    )
    const height = 21 + stepY * rowKeys.length
    const canvas = svg('svg', {
      class: 'flow-graph',
      width,
      height,
      viewBox: `0 0 ${width} ${height}`,
      role: 'group',
      'aria-label': '工作流图，按 Tab 选择节点并打开 Bot 私聊'
    })
    const defs = svg('defs')
    const marker = svg('marker', {
      id: 'arrow',
      viewBox: '0 0 8 8',
      refX: 7,
      refY: 4,
      markerWidth: 6,
      markerHeight: 6,
      orient: 'auto-start-reverse'
    })
    marker.append(svg('path', { d: 'M0,0 L8,4 L0,8 Z', fill: '#6b8877' }))
    defs.append(marker)
    canvas.append(defs)
    rowKeys.forEach((k, ri) => {
      const stage = flow.stages?.[k] || {}
      const phase = phases[stage.kind] || stage.kind || '步骤'
      const rounds = Number(stage.rounds)
      canvas.append(
        svg(
          'text',
          { x: left, y: 24 + ri * stepY, class: 'stage-heading' },
          `${String(ri + 1).padStart(2, '0')}  ${
            phase
          }${rounds > 1 ? ' · ' + (stage.kind === 'loop' ? '最多 ' : '') + rounds + ' 轮' : ''}`
        )
      )
      rows
        .get(k)
        .forEach((node, ci) =>
          positions.set(node.id, { x: left + ci * stepX, y: 35 + ri * stepY, row: ri, node })
        )
    })
    ;(flow.edges || []).forEach((edge) => {
      const a = positions.get(edge.from),
        b = positions.get(edge.to)
      if (!a || !b) {
        return
      }
      let d,
        tx,
        ty,
        loop = false
      if (a.row === b.row && a.x < b.x) {
        d = `M ${a.x + boxW} ${a.y + boxH / 2} H ${b.x - 2}`
        tx = (a.x + boxW + b.x) / 2
        ty = a.y + boxH / 2 - 6
      } else if (a.row === b.row) {
        loop = true
        const x1 = a.x + boxW * 0.72,
          x2 = b.x + boxW * 0.28,
          track = a.y + boxH + 25
        d = `M ${x1} ${a.y + boxH} V ${track} H ${x2} V ${b.y + boxH + 2}`
        tx = (x1 + x2) / 2
        ty = track - 4
      } else {
        const x1 = a.x + boxW * 0.8,
          x2 = b.x + boxW * 0.76,
          y1 = a.y + boxH,
          y2 = b.y - 2,
          track = y1 + 33
        d = `M ${x1} ${y1} V ${track} H ${x2} V ${y2}`
        tx = (x1 + x2) / 2
        ty = track - 4
      }
      canvas.append(
        svg('path', { d, class: `edge${loop ? ' loop' : ''}`, 'marker-end': 'url(#arrow)' })
      )
      if (edge.label) {
        canvas.append(
          svg('text', { x: tx, y: ty, class: 'edge-label', 'text-anchor': 'middle' }, edge.label)
        )
      }
    })
    const run = findRun()
    positions.forEach(({ x, y, node }) => {
      const isNext =
        canRun(run) &&
        run.stage_index === node.stage &&
        flow.stages?.[node.stage]?.bot_ids?.[run.turn_index] === node.bot_id
      const group = svg('g', {
        class: `node${isNext ? ' pending' : ''}`,
        role: 'button',
        tabindex: '0',
        'aria-label': `与 ${node.label} 私聊`
      })
      const name = String(node.label || botLabel(node.bot_id))
      group.append(
        svg('title', {}, `${name} · 打开私聊`),
        svg('rect', { x, y, width: boxW, height: boxH, rx: 8, class: 'node-box' }),
        svg(
          'text',
          { x: x + 11, y: y + 20, class: 'node-name' },
          Array.from(name).length > 14 ? `${Array.from(name).slice(0, 13).join('')}…` : name
        ),
        svg(
          'text',
          { x: x + 11, y: y + 36, class: 'node-action' },
          `${isNext ? '待执行 · ' : ''}打开私聊 ↗`
        )
      )
      group.onclick = () => openChat(node.bot_id, selectedRun, group)
      group.onkeydown = (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          openChat(node.bot_id, selectedRun, group)
        }
      }
      canvas.append(group)
    })
    target.append(canvas)
  }
  let draftRun = '',
    pendingDelivery = null
  const groupSending = new Set()
  function renderGroup(run) {
    const recipient = $('group-recipient')
    if (draftRun !== run.id) {
      draftRun = run.id
      $('group-message').value = ''
      pendingDelivery = null
      feedback('group-feedback')
      selectOptions(
        recipient,
        run.plan.participants.map((id) => [id, `请 ${botLabel(id)} 回复`]),
        '',
        '发给全组'
      )
    }
    const sending = groupSending.has(run.id)
    recipient.disabled = sending
    $('group-message').disabled = sending
    $('group-send').disabled = sending || !run || Boolean(run.discussion_pending && recipient.value)
    $('group-pending').textContent = run.discussion_pending
      ? `正在等待 ${botLabel(run.discussion_pending.bot_id)} 回复提问…`
      : run.status === 'running'
        ? '后续步骤可读取你的群组发言。'
        : '可点名成员，继续讨论本次运行。'
  }
  $('group-recipient').onchange = () => {
    if (findRun()) {
      renderGroup(findRun())
    }
  }
  $('group-form').onsubmit = async (e) => {
    e.preventDefault()
    const run = findRun(),
      message = $('group-message').value.trim(),
      recipient = $('group-recipient').value
    if (!run || !message || groupSending.has(run.id)) {
      return
    }
    if (
      !pendingDelivery ||
      pendingDelivery.message !== message ||
      pendingDelivery.recipient !== recipient
    ) {
      pendingDelivery = { message, recipient, message_id: crypto.randomUUID().replaceAll('-', '') }
    }
    groupSending.add(run.id)
    renderGroup(run)
    try {
      const result = await api(`${paths.run(run.id)}/messages`, pendingDelivery)
      if (selectedRun === run.id) {
        pendingDelivery = null
        $('group-message').value = ''
        feedback('group-feedback')
      }
      updateRuns(result.run)
    } catch (err) {
      if (selectedRun === run.id) {
        feedback('group-feedback', err.message, true)
      }
    } finally {
      groupSending.delete(run.id)
      if (selectedRun === run.id) {
        renderGroup(findRun())
      }
    }
  }
  async function pollConversation() {
    try {
      const base = findRun()
      if (!document.hidden && selectedView === 'workflows' && base) {
        const cursor = base.event_seq ?? base.events.at(-1)?.seq ?? 0
        const { run } = await api(`${paths.run(base.id)}/updates/${cursor}`)
        if (
          selectedRun === base.id &&
          findRun() === base &&
          (run.event_seq !== cursor ||
            run.status !== base.status ||
            Boolean(run.busy) !== Boolean(base.busy))
        ) {
          updateRuns({ ...base, ...run, events: [...base.events, ...run.events] })
        }
      }
    } catch (err) {
      if (selectedView === 'workflows') {
        feedback('run-feedback', err.message, true)
      }
    } finally {
      setTimeout(pollConversation, 1000)
    }
  }
  setTimeout(pollConversation, 1000)
  function renderRun() {
    const run = findRun()
    $('run-panel').hidden = !run
    renderControls()
    if (!run) {
      return
    }
    renderGroup(run)
    $('run-title').textContent = run.task || '运行记录'
    $('run-status').textContent = statusLabels[run.status] || run.status
    const list = $('events')
    list.replaceChildren()
    if (!run.events?.length) {
      list.append(dom('li', 'empty', '等待第一个 Bot 发言。'))
      return
    }
    run.events.forEach((event, index) => {
      const li = dom('li'),
        details = dom('details')
      if (event.kind === 'direct') {
        return
      }
      const who =
        event.kind === 'user'
          ? `你${event.recipient ? ' → ' + botLabel(event.recipient) : ''}`
          : event.kind === 'reply_error'
            ? '点名回复失败'
            : event.bot_id
              ? botLabel(event.bot_id)
              : '工作流'
      const source = [
        who,
        event.at ? new Date(event.at).toLocaleTimeString() : '',
        Number.isInteger(event.stage) ? `阶段 ${event.stage + 1}` : '',
        Number.isInteger(event.round) ? `第 ${event.round} 轮` : ''
      ]
        .filter(Boolean)
        .join(' · ')
      details.append(dom('summary', null, `${index + 1}. ${source}`))
      details.append(dom('pre', null, event.text || event.message || ''))
      details.open = index === run.events.length - 1
      li.append(details)
      list.append(li)
    })
  }
  function updateRuns(run) {
    const old = findRun(run.id)
    if (old && (old.event_seq ?? old.events.length) > (run.event_seq ?? run.events.length)) {
      return
    }
    upsert(state.runs, run)
    if (selectedFlow === run.workflow_id) {
      renderFlow()
    }
  }
  async function advance(id) {
    if (!id || stepping.has(id) || stopping.has(id) || !canRun(findRun(id))) {
      return false
    }
    stepping.add(id)
    renderControls()
    let ok = false
    try {
      const { run } = await api(`${paths.run(id)}/advance`, {})
      const latest = findRun(id)
      if (!(latest && !canRun(latest) && canRun(run))) {
        updateRuns(run)
      }
      ok = canRun(findRun(id)) && !stopping.has(id)
    } catch (e) {
      if (selectedRun === id) {
        feedback('run-feedback', e.message, true)
      }
    } finally {
      stepping.delete(id)
      renderControls()
    }
    return ok
  }
  async function autoRun(id) {
    if (auto.has(id) || stepping.has(id) || !canRun(findRun(id))) {
      return
    }
    auto.add(id)
    renderControls()
    try {
      while (auto.has(id) && canRun(findRun(id))) {
        if (!(await advance(id))) {
          break
        }
      }
    } finally {
      auto.delete(id)
      renderControls()
    }
  }
  $('step').onclick = () => advance(selectedRun)
  $('continue').onclick = () => autoRun(selectedRun)
  $('stop').onclick = async () => {
    const id = selectedRun
    if (!id) {
      return
    }
    auto.delete(id)
    stopping.add(id)
    renderControls()
    try {
      const { run } = await api(`${paths.run(id)}/stop`, {})
      updateRuns(run)
    } catch (e) {
      feedback('run-feedback', e.message, true)
    } finally {
      stopping.delete(id)
      renderControls()
    }
  }
  $('workflow-picker').onchange = (e) => {
    selectedFlow = e.target.value
    selectedRun = ''
    feedback('run-feedback')
    renderFlow()
  }
  $('run-picker').onchange = (e) => {
    selectedRun = e.target.value
    feedback('run-feedback')
    renderFlow()
  }
  $('draft-form').onsubmit = async (e) => {
    e.preventDefault()
    const text = $('draft-text').value.trim()
    if (!text) {
      return
    }
    const plan = $('planner').value
    const form = e.currentTarget
    form.dataset.busy = '1'
    renderControls()
    feedback('draft-feedback', plan ? '正在等待编排 Bot 生成并验证草案…' : '正在生成工作流…')
    try {
      const { workflow } = await api('/api/workflows', plan ? { text, planner_id: plan } : { text })
      upsert(state.workflows, workflow)
      selectedFlow = workflow.id
      selectedRun = ''
      renderFlow()
      feedback('draft-feedback', '工作流已保存。请核对下方流程图，填写本次任务后再开始运行。')
    } catch (err) {
      feedback('draft-feedback', err.message, true)
    } finally {
      delete form.dataset.busy
      renderControls()
    }
  }
  $('run-form').onsubmit = async (e) => {
    e.preventDefault()
    const task = $('task').value.trim(),
      fid = selectedFlow,
      automatic = $('auto-start').checked
    if (!task || !fid) {
      return
    }
    const form = e.currentTarget
    form.dataset.busy = '1'
    renderControls()
    feedback('run-feedback')
    try {
      const { run } = await api(`${paths.flow(fid)}/runs`, { task })
      selectedFlow = fid
      selectedRun = run.id
      updateRuns(run)
      if (automatic) {
        autoRun(run.id)
      }
    } catch (err) {
      feedback('run-feedback', err.message, true)
    } finally {
      delete form.dataset.busy
      renderControls()
    }
  }
  function renderBotList() {
    const list = $('bot-list')
    list.replaceChildren()
    if (!state.bots.length) {
      list.append(dom('p', 'empty', '暂无 Bot。先创建一个角色，再为它添加资源。'))
      return
    }
    state.bots.forEach((b) => {
      const btn = dom('button', `bot-select${selectedBot === b.id ? ' active' : ''}`)
      btn.type = 'button'
      btn.setAttribute('aria-pressed', String(selectedBot === b.id))
      btn.append(dom('strong', null, b.name), dom('small', null, labels[b.provider] || b.provider))
      btn.onclick = () => editBot(b.id)
      list.append(btn)
    })
  }
  function capabilities() {
    const key = $('provider').value,
      cap = state.capabilities[key]
    $('provider-info').textContent = cap
      ? [
          cap.native,
          cap.launch ? `启动：${cap.launch}` : '',
          cap.plugins ? `插件：${cap.plugins}` : '',
          cap.reason,
          '审阅 / 开发模式由各 Agent 的原生许可机制执行。',
          selectedBot && botById(selectedBot)?.profile_path
            ? `此 Bot 的 Profile：${botById(selectedBot).profile_path}`
            : '',
          selectedBot && botById(selectedBot)?.workspace
            ? `此 Bot 的工作目录：${botById(selectedBot).workspace}`
            : ''
        ]
          .filter(Boolean)
          .join('\n')
      : '读取 Agent 能力后在此显示原生支持与运行条件。'
  }
  function resourceHelp() {
    const kind = $('resource-kind').value,
      selected = botById(selectedBot)?.provider
    const suggestions = {
      skill: ['my-skill', '使用 Markdown 描述技能。'],
      instruction: ['project-rules', '使用 Markdown 写附加指令，随此 Bot 的角色指令加载。'],
      mcp: ['my-server', 'MCP 内容格式：{"url":"https://example.org/mcp"}。不要在地址里填写密钥。'],
      plugin: [
        'my-plugin',
        ['codex', 'claude'].includes(selected)
          ? '填写 {"ref":"my-plugin@my-market"}；先在此 Bot 的原生配置目录安装插件。'
          : '填写 {"ref":"my-plugin"}；需先准备此 Bot 的本地插件目录。'
      ]
    }
    $('resource-name').placeholder = suggestions[kind][0]
    $('resource-help').textContent =
      `${suggestions[kind][1]} 名称使用 1–48 个小写英文字母、数字或短横线。`
  }
  function resourceRows() {
    const list = $('resource-list')
    list.replaceChildren()
    if (!resources.length) {
      list.append(dom('p', 'empty', '尚未配置独立资源。'))
      return
    }
    resources.forEach((r) => {
      const item = dom('div', 'resource-row')
      const btn = dom('button', 'resource-item', `${kinds[r.kind] || r.kind} · ${r.name}`)
      btn.type = 'button'
      btn.onclick = () => {
        $('resource-kind').value = r.kind
        $('resource-name').value = r.name
        $('resource-content').value = r.content || ''
        resourceHelp()
        $('resource-content').focus()
      }
      const remove = dom('button', 'resource-remove', '移除')
      remove.type = 'button'
      remove.setAttribute('aria-label', `移除 ${r.name}`)
      remove.onclick = async () => {
        const id = selectedBot
        if (!id || !confirm(`从当前 Bot 移除 ${r.name}？`)) {
          return
        }
        remove.disabled = true
        try {
          await api(`${paths.bot(id)}/resources/remove`, { kind: r.kind, name: r.name })
          if (selectedBot === id) {
            await getResources(id)
            if ($('resource-kind').value === r.kind && $('resource-name').value === r.name) {
              $('resource-form').reset()
            }
            resourceHelp()
            feedback('resource-feedback', '资源已移除。')
          }
        } catch (err) {
          if (selectedBot === id) {
            feedback('resource-feedback', err.message, true)
          }
        } finally {
          remove.disabled = false
        }
      }
      item.append(btn, remove)
      list.append(item)
    })
  }
  async function getResources(id) {
    try {
      const data = await api(`${paths.bot(id)}/resources`)
      if (selectedBot !== id) {
        return
      }
      resources = data.resources
      resourceRows()
    } catch (err) {
      if (selectedBot === id) {
        feedback('resource-feedback', err.message, true)
      }
    }
  }
  function editBot(id) {
    selectedBot = id
    const b = botById(id)
    $('profile-chat').hidden = !b
    $('resources-panel').hidden = !b
    $('editor-title').textContent = b ? `编辑 ${b.name}` : '新建 Bot'
    $('save-bot').textContent = b ? '保存修改' : '创建 Bot'
    $('bot-name').value = b?.name || ''
    $('bot-instructions').value = b?.instructions || ''
    $('provider').value = b?.provider || 'codex'
    $('permission').value = b?.permission_mode || 'review'
    $('provider').disabled = !!b
    resources = []
    resourceRows()
    $('resource-form').reset()
    resourceHelp()
    feedback('resource-feedback')
    feedback('bot-feedback')
    capabilities()
    renderBotList()
    if (b) {
      getResources(b.id)
    }
  }
  $('new-bot').onclick = () => {
    editBot('')
    $('bot-name').focus()
  }
  $('provider').onchange = capabilities
  $('resource-kind').onchange = resourceHelp
  $('bot-form').onsubmit = async (e) => {
    e.preventDefault()
    const id = selectedBot,
      name = $('bot-name').value.trim(),
      instructions = $('bot-instructions').value
    const permission_mode = $('permission').value
    if (!name) {
      return
    }
    $('save-bot').disabled = true
    feedback('bot-feedback')
    try {
      const data = await api(
        id ? `${paths.bot(id)}/edit` : '/api/bots',
        id
          ? { name, instructions, permission_mode }
          : { name, instructions, permission_mode, provider: $('provider').value }
      )
      upsert(state.bots, data.bot)
      renderExamples()
      renderPlanners()
      if (selectedBot === id) {
        editBot(data.bot.id)
        feedback(
          'bot-feedback',
          id ? 'Bot 配置已保存。' : 'Bot 已创建，可以添加资源，也可以在工作流中使用此名称。'
        )
      } else {
        renderBotList()
      }
    } catch (err) {
      feedback('bot-feedback', err.message, true)
    } finally {
      $('save-bot').disabled = false
    }
  }
  $('resource-form').onsubmit = async (e) => {
    e.preventDefault()
    const id = selectedBot
    if (!id) {
      return
    }
    const kind = $('resource-kind').value,
      name = $('resource-name').value.trim(),
      content = $('resource-content').value
    $('save-resource').disabled = true
    feedback('resource-feedback')
    try {
      await api(`${paths.bot(id)}/resources`, { kind, name, content })
      if (selectedBot === id) {
        await getResources(id)
        feedback('resource-feedback', '资源已保存。')
      }
    } catch (err) {
      if (selectedBot === id) {
        feedback('resource-feedback', err.message, true)
      }
    } finally {
      $('save-resource').disabled = false
    }
  }
  function renderMessages(messages) {
    const area = $('messages')
    area.replaceChildren()
    if (!messages.length) {
      area.append(dom('p', 'empty', '还没有私聊消息。'))
    }
    messages.forEach((m) => {
      const isUser = m.role === 'user'
      const node = dom('div', `bubble${isUser ? ' user' : ''}`)
      node.append(dom('b', null, isUser ? '我' : botLabel(chatBot)), dom('p', null, m.content))
      area.append(node)
    })
    area.scrollTop = area.scrollHeight
  }
  async function openChat(id, run, launcher) {
    if (!id) {
      return
    }
    const version = ++chatVersion
    chatLauncher = launcher
    chatBot = id
    chatRun = run || ''
    $('chat').hidden = false
    document.body.classList.add('chat-open')
    $('chat-name').textContent = botLabel(id)
    $('chat-context').textContent = chatRun
      ? `工作流私聊 · ${findRun(chatRun)?.task || '当前运行'}`
      : 'Bot 独立私聊 · 与工作流记录分开保存'
    $('forward-wrap').hidden = !chatRun || !canRun(findRun(chatRun))
    $('forward').checked = false
    $('chat-form').reset()
    const isSending = sending.has(draftKey(chatBot, chatRun))
    $('send-message').disabled = isSending
    $('send-message').textContent = isSending ? '等待回复…' : '发送'
    $('messages').replaceChildren(dom('p', 'empty', '正在读取私聊记录…'))
    feedback('chat-feedback')
    $('message').focus()
    try {
      const data = await api(
        `${paths.bot(id)}/chat${chatRun ? '?run_id=' + encodeURIComponent(chatRun) : ''}`
      )
      if (version === chatVersion) {
        renderMessages(data.messages)
      }
    } catch (err) {
      if (version === chatVersion) {
        $('messages').replaceChildren()
        feedback('chat-feedback', err.message, true)
      }
    }
  }
  function closeChat() {
    chatVersion++
    chatBot = ''
    chatRun = ''
    $('chat').hidden = true
    document.body.classList.remove('chat-open')
    if (chatLauncher?.isConnected) {
      chatLauncher.focus()
    } else {
      $(selectedView === 'bots' ? 'nav-bots' : 'nav-workflows').focus()
    }
  }
  $('profile-chat').onclick = (e) => openChat(selectedBot, '', e.currentTarget)
  $('close-chat').onclick = closeChat
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('chat').hidden) {
      closeChat()
    }
  })
  $('chat-form').onsubmit = async (e) => {
    e.preventDefault()
    const id = chatBot,
      rid = chatRun,
      msg = $('message').value.trim(),
      forward = !!rid && !$('forward-wrap').hidden && $('forward').checked
    if (!id || !msg) {
      return
    }
    const key = draftKey(id, rid)
    if (sending.has(key)) {
      return
    }
    sending.add(key)
    $('send-message').disabled = true
    $('send-message').textContent = '等待回复…'
    feedback('chat-feedback', `正在等待 ${botLabel(id)} 回复…`)
    try {
      const data = await api(`${paths.bot(id)}/chat`, { message: msg, run_id: rid, forward })
      if (chatBot === id && chatRun === rid) {
        ++chatVersion
        renderMessages(data.messages)
        if ($('message').value.trim() === msg) {
          $('message').value = ''
        }
        $('forward').checked = false
        feedback(
          'chat-feedback',
          data.forward_error
            ? `私聊已保存。指示未加入工作流。${data.forward_error}`
            : data.forwarded
              ? '私聊已保存，指示已加入该 Bot 的待处理队列。'
              : '',
          !!data.forward_error
        )
      }
    } catch (err) {
      if (chatBot === id && chatRun === rid) {
        feedback('chat-feedback', err.message, true)
      }
    } finally {
      sending.delete(key)
      if (chatBot === id && chatRun === rid) {
        $('send-message').disabled = false
        $('send-message').textContent = '发送'
      }
    }
  }
  function renderPlanners() {
    const old = $('planner').value
    selectOptions(
      $('planner'),
      state.bots.map((b) => [b.id, `由 ${b.name} 帮我编排`]),
      old,
      '本地规则（无需调用模型）'
    )
  }
  async function refresh() {
    $('refresh').disabled = true
    try {
      const data = await api('/api/state')
      Object.assign(state, data)
      notice('')
      renderBotList()
      renderExamples()
      renderPlanners()
      renderFlow()
      capabilities()
      if (selectedBot) {
        getResources(selectedBot)
      }
    } catch (err) {
      notice(`未能读取工作台：${err.message}`)
    } finally {
      $('refresh').disabled = false
    }
  }
  $('nav-workflows').onclick = () => view('workflows')
  $('nav-bots').onclick = () => view('bots')
  $('refresh').onclick = refresh
  editBot('')
  renderExamples()
  renderPlanners()
  renderFlow()
  refresh()
})()
