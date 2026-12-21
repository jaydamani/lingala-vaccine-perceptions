import { PipecatClient, RTVIEvent } from '@pipecat-ai/client-js';
import {
  AVAILABLE_TRANSPORTS,
  DEFAULT_TRANSPORT,
  PROJECT_NAME,
  TRANSPORT_CONFIG,
  createTransport,
} from './config';

// The bot's outcomes (interview.py): heading and tone for the banner and summary.
const OUTCOMES = {
  completed: ['Interview completed', 'good'],
  stopped_early: ['Ended early', 'warn'],
  declined: ['Declined to take part', 'warn'],
  under_age: ['Not eligible: under age', 'warn'],
  no_response: ['No response', 'warn'],
  disconnected: ['Disconnected before the end', 'muted'],
};

function el(tag, className = '', text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const chips = (themes = []) => themes.map((t) => el('span', 'chip', t));

class VoiceChatClient {
  constructor() {
    this.client = null;
    this.transportType = DEFAULT_TRANSPORT;
    this.isConnected = false;

    this.setupDOM();
    this.setupEventListeners();
    this.addEvent('initialized', 'Client initialized');
  }

  setupDOM() {
    document.title = PROJECT_NAME;
    document.getElementById('title').textContent = PROJECT_NAME;
    this.transportSelect = document.getElementById('transport-select');
    this.connectBtn = document.getElementById('connect-btn');
    this.micBtn = document.getElementById('mic-btn');
    this.micStatus = document.getElementById('mic-status');
    this.conversationLog = document.getElementById('conversation-log');
    this.eventsLog = document.getElementById('events-log');
    this.interviewLog = document.getElementById('interview-log');
    this.interviewTitle = document.getElementById('interview-title');

    // Populate transport selector with available transports
    this.transportSelect.innerHTML = '';
    AVAILABLE_TRANSPORTS.forEach((transport) => {
      const option = document.createElement('option');
      option.value = transport;
      option.textContent =
        transport.charAt(0).toUpperCase() + transport.slice(1);
      if (transport === 'smallwebrtc') {
        option.textContent = 'SmallWebRTC';
      } else if (transport === 'daily') {
        option.textContent = 'Daily';
      } else if (transport === 'livekit') {
        option.textContent = 'LiveKit';
      } else if (transport === 'websocket') {
        option.textContent = 'WebSocket';
      }
      this.transportSelect.appendChild(option);
    });

    // Hide transport selector if only one transport
    if (AVAILABLE_TRANSPORTS.length === 1) {
      this.transportSelect.hidden = true;
    }

    // Add placeholder message
    this.addConversationMessage(
      'Connect to start talking with your bot',
      'placeholder',
    );
  }

  setupEventListeners() {
    this.transportSelect.addEventListener('change', (e) => {
      this.transportType = e.target.value;
      this.addEvent('transport-changed', this.transportType);
    });

    this.connectBtn.addEventListener('click', () => {
      if (this.isConnected) {
        this.disconnect();
      } else {
        this.connect();
      }
    });

    this.micBtn.addEventListener('click', () => {
      if (this.client) {
        const newState = !this.client.isMicEnabled;
        this.client.enableMic(newState);
        this.updateMicButton(newState);
      }
    });
  }

  async connect() {
    // Cold starts can take ~10s: lock the button so a second click can't start a second call.
    this.connectBtn.disabled = true;
    this.connectBtn.textContent = 'Connecting…';
    this.transportSelect.disabled = true;
    try {
      this.addEvent('connecting', `Using ${this.transportType} transport`);

      // A fresh call: set before connecting, since the bot's messages can beat onConnected.
      this.call = { answers: {}, latencies: [], outcome: 'disconnected', started: Date.now(), ended: false };
      this.conversationLog.innerHTML = '';
      this.renderInterview();

      // Create transport using config
      const transport = await createTransport(this.transportType);

      // Create client
      this.client = new PipecatClient({
        transport,
        enableMic: true,
        enableCam: false,
        callbacks: {
          onConnected: () => {
            this.onConnected();
          },
          onDisconnected: () => {
            this.onDisconnected();
          },
          onTransportStateChanged: (state) => {
            this.addEvent('transport-state', state);
          },
          onBotReady: () => {
            this.addEvent('bot-ready', 'Bot is ready to talk');
          },
          // The bot sends its questions, then every line of its call record (bot.py).
          onServerMessage: (data) => this.onCallMessage(data),
          onError: (error) => {
            this.addEvent('error', error.message);
          },
        },
      });

      // Setup audio
      this.setupAudio();

      // Start bot and connect using config
      const connectParams = TRANSPORT_CONFIG[this.transportType];
      if (this.transportType === 'websocket') {
        // WebSocket connects in two steps: start the bot to obtain the
        // WebSocket URL (and optional token), then connect to it.
        const { wsUrl, token } = await this.client.startBot(connectParams);
        await this.client.connect({
          wsUrl: token ? `${wsUrl}?token=${encodeURIComponent(token)}` : wsUrl,
        });
      } else {
        await this.client.startBotAndConnect(connectParams);
      }
    } catch (error) {
      this.addEvent('error', error.message);
      console.error('Connection error:', error);
      if (!this.isConnected) {
        this.connectBtn.disabled = false;
        this.connectBtn.textContent = 'Connect';
        this.transportSelect.disabled = false;
      }
    }
  }

  async disconnect() {
    if (this.client) {
      await this.client.disconnect();
    }
  }

  setupAudio() {
    this.client.on(RTVIEvent.TrackStarted, (track, participant) => {
      if (!participant?.local && track.kind === 'audio') {
        this.addEvent('track-started', 'Bot audio track');
        const audio = document.createElement('audio');
        audio.autoplay = true;
        audio.srcObject = new MediaStream([track]);
        document.body.appendChild(audio);
      }
    });
  }

  onConnected() {
    this.isConnected = true;
    this.connectBtn.disabled = false;
    this.connectBtn.textContent = 'Disconnect';
    this.connectBtn.classList.add('disconnect');
    this.micBtn.disabled = false;
    this.transportSelect.disabled = true;
    this.updateMicButton(this.client.isMicEnabled);
    this.addEvent('connected', 'Successfully connected to bot');
  }

  onDisconnected() {
    this.isConnected = false;
    this.connectBtn.disabled = false;
    this.connectBtn.textContent = 'Connect';
    this.connectBtn.classList.remove('disconnect');
    this.micBtn.disabled = true;
    this.transportSelect.disabled = false;
    this.updateMicButton(false);
    this.addEvent('disconnected', 'Disconnected from bot');
    if (this.call && !this.call.ended) {
      this.call.ended = true;
      this.call.duration = Date.now() - this.call.started;
      this.renderInterview();
      this.showSummary();
    }
  }

  onCallMessage(data) {
    if (data?.type === 'call_questions') {
      this.questions = data.questions; // the same every call, so kept across calls
    } else if (data?.type === 'call_line' && this.call) {
      const { kind, text, fields } = data;
      const [verb, id] = kind.split(' '); // "answer <question id>", "skipped <question id>"
      if (kind === 'user' || kind === 'assistant') {
        this.addConversationMessage(text, kind === 'user' ? 'user' : 'bot');
        if (kind === 'user') this.call.lastUser = text;
        return;
      }
      if (kind === 'latency') {
        // user stopped speaking -> bot started speaking, for the reply to the last user turn
        this.call.latencies.push({ ms: fields.ms, parts: fields.parts ?? {}, after: this.call.lastUser });
        return;
      }
      if (kind === 'outcome') this.call.outcome = text;
      else if (kind === 'consent' || kind === 'age') this.call[kind] = fields;
      else if (kind === 'end_interview') this.call.reason = fields.reason;
      else if (verb === 'answer' || verb === 'skipped') {
        this.call.answers[id] = { ...fields, skipped: verb === 'skipped' };
      } else return;
    } else return;
    this.renderInterview();
  }

  // One row per step of the interview: consent, age, then every question in full.
  steps() {
    const { consent, age, answers, outcome, ended } = this.call;
    const rows = [
      {
        label: 'Consent',
        answer: consent && `${consent.consented ? 'Yes' : 'No'}: "${consent.quote}"`,
      },
      {
        label: 'Age',
        answer:
          age && `${age.age}, ${age.eligible ? 'eligible' : 'not eligible'}`,
      },
      ...(this.questions ?? []).map((q) => {
        const a = answers[q.id];
        return {
          label: q.text,
          question: true,
          answer: a && !a.skipped ? `"${a.summary}"` : null,
          themes: a && !a.skipped ? a.themes : [],
          skipped: a?.skipped,
        };
      }),
    ];
    const over = ended || outcome !== 'disconnected';
    let current = !over;
    for (const row of rows) {
      if (row.answer) row.state = 'done';
      else if (row.skipped) row.state = 'skipped';
      else if (current) {
        row.state = 'current';
        current = false;
      } else row.state = over ? 'unreached' : 'todo';
    }
    return rows;
  }

  // B: the live checklist beside the transcript.
  renderInterview() {
    this.interviewLog.innerHTML = '';
    if (!this.call) return;
    const rows = this.steps();
    const qs = rows.filter((r) => r.question);
    this.interviewTitle.textContent = `Interview · ${qs.filter((r) => r.state === 'done').length} / ${qs.length}`;
    if (this.call.ended || this.call.outcome !== 'disconnected') {
      const [title, tone] = OUTCOMES[this.call.outcome] ?? [this.call.outcome, 'muted'];
      this.interviewLog.append(
        el('div', `banner ${tone}`, this.call.reason ? `${title}: ${this.call.reason}` : title),
      );
    }
    const list = el('ul', 'steps');
    for (const row of rows) {
      const li = el('li', row.state);
      const body = el('div');
      body.append(el('div', 'label', row.label));
      const note = {
        current: 'asking now',
        skipped: 'skipped',
        unreached: 'not reached',
      }[row.state];
      if (row.answer) body.append(el('div', 'answer', row.answer), ...chips(row.themes));
      else if (note) body.append(el('div', 'note', note));
      li.append(el('span', 'dot'), body);
      list.append(li);
    }
    this.interviewLog.append(list);
  }

  // The end-of-call summary, shown over the page.
  showSummary() {
    const { outcome, reason, consent, age, duration } = this.call;
    const [title, tone] = OUTCOMES[outcome] ?? [outcome, 'muted'];
    const rows = this.steps();
    const qs = rows.filter((r) => r.question);
    // Over the page, so it can't be missed; closing it leaves the transcript beneath.
    const card = el('dialog', 'summary-card');

    const head = el('div', 'summary-head');
    const heading = el('div');
    heading.append(el('h3', '', title));
    if (reason) heading.append(el('div', 'note', reason));
    head.append(heading, el('span', `badge ${tone}`, outcome.replace('_', ' ')));

    const stats = el('div', 'summary-stats');
    const mins = Math.floor(duration / 60000);
    const secs = String(Math.floor(duration / 1000) % 60).padStart(2, '0');
    for (const [value, label] of [
      [`${qs.filter((r) => r.state === 'done').length} / ${qs.length}`, 'questions answered'],
      [`${mins}:${secs}`, 'duration'],
      [age?.age ?? '–', age ? (age.eligible ? 'age · eligible' : 'age · not eligible') : 'age'],
      [consent ? (consent.consented ? 'Yes' : 'No') : '–', 'consent'],
    ]) {
      const stat = el('div');
      stat.append(el('b', '', value), el('span', '', label));
      stats.append(stat);
    }

    const table = el('table');
    const header = el('tr');
    header.append(el('th', '', 'Question'), el('th', '', 'Answer'), el('th', '', 'Themes'));
    table.append(header);
    for (const row of qs) {
      const tr = el('tr', row.state);
      const themes = el('td');
      themes.append(...chips(row.themes));
      tr.append(
        el('td', '', row.label),
        el('td', '', row.answer ?? { skipped: 'skipped', current: 'asked, no answer' }[row.state] ?? 'not reached'),
        themes,
      );
      table.append(tr);
    }

    const interview = el('div');
    interview.append(stats, table);
    const latency = this.latencyPage();
    latency.hidden = true;

    const actions = el('form', 'summary-actions');
    actions.method = 'dialog'; // its Close button closes the dialog natively, as Escape does
    const toggle = el('button', 'control', 'Latency →');
    toggle.type = 'button';
    toggle.addEventListener('click', () => {
      latency.hidden = !latency.hidden;
      interview.hidden = !latency.hidden;
      toggle.textContent = latency.hidden ? 'Latency →' : '← Interview';
    });
    actions.append(toggle, el('button', 'control', 'Close'));
    card.append(head, interview, latency, actions);

    card.addEventListener('close', () => card.remove());
    document.body.append(card);
    card.showModal();
  }

  // The summary's second page: response latency per bot reply (UserBotLatencyObserver).
  latencyPage() {
    const turns = this.call.latencies;
    const sorted = turns.map((t) => t.ms).sort((a, b) => a - b);
    // Same nearest-rank percentile as the call file's call_end line (interview.py).
    const pct = (q) => (sorted.length ? `${sorted[Math.floor(q * (sorted.length - 1))]} ms` : '–');
    const page = el('div');

    const stats = el('div', 'summary-stats');
    for (const [value, label] of [
      [turns.length, 'replies measured'],
      [pct(0.5), 'median'],
      [pct(0.95), 'p95'],
      [pct(1), 'slowest'],
    ]) {
      const stat = el('div');
      stat.append(el('b', '', value), el('span', '', label));
      stats.append(stat);
    }

    // Where the time goes: each stage's average over all replies (a stage a reply skipped counts 0).
    const stages = {};
    for (const { parts } of turns) {
      for (const [name, ms] of Object.entries(parts)) stages[name] = (stages[name] ?? 0) + ms;
    }
    const avgTotal = turns.reduce((sum, t) => sum + t.ms, 0) / (turns.length || 1);
    const byStage = el('table');
    const stageHeader = el('tr');
    stageHeader.append(el('th', '', 'Stage · service'), el('th', '', 'Average'), el('th', '', 'Share'));
    byStage.append(stageHeader);
    for (const [name, sum] of Object.entries(stages).sort((a, b) => b[1] - a[1])) {
      const avg = Math.round(sum / turns.length);
      const share = el('td', 'latency');
      const bar = el('span', 'bar');
      bar.style.width = `${(avg / avgTotal) * 100}%`;
      share.append(el('span', '', `${Math.round((avg / avgTotal) * 100)}%`), bar);
      const tr = el('tr', 'done');
      tr.append(el('td', '', name), el('td', '', `${avg} ms`), share);
      byStage.append(tr);
    }

    const table = el('table');
    const header = el('tr');
    header.append(el('th', '', '#'), el('th', '', 'Reply to'), el('th', '', 'Latency'));
    table.append(header);
    const max = sorted.at(-1) ?? 1;
    turns.forEach(({ ms, parts, after }, i) => {
      const tr = el('tr', 'done');
      const reply = el('td');
      reply.append(el('div', '', after ? `"${after}"` : '(opening)'));
      const split = Object.entries(parts).map(([name, v]) => `${name} ${v} ms`).join(' · ');
      if (split) reply.append(el('div', 'note', split));
      const cell = el('td', 'latency');
      const bar = el('span', 'bar');
      bar.style.width = `${(ms / max) * 100}%`;
      cell.append(el('span', '', `${ms} ms`), bar);
      tr.append(el('td', '', i + 1), reply, cell);
      table.append(tr);
    });
    if (!turns.length) {
      const tr = el('tr');
      const td = el('td', '', 'No replies measured.');
      td.colSpan = 3;
      tr.append(td);
      table.append(tr);
    }

    page.append(stats);
    if (Object.keys(stages).length) page.append(byStage);
    page.append(table);
    return page;
  }

  updateMicButton(enabled) {
    this.micStatus.textContent = enabled ? 'Mic on' : 'Mic off';
    this.micBtn.classList.toggle('on', enabled);
  }

  addConversationMessage(text, role) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `conversation-message ${role}`;

    if (role === 'placeholder') {
      messageDiv.textContent = text;
    } else {
      const roleSpan = document.createElement('div');
      roleSpan.className = 'role';
      roleSpan.textContent = role === 'user' ? 'You' : 'Bot';

      const textDiv = document.createElement('div');
      textDiv.textContent = text;

      messageDiv.appendChild(roleSpan);
      messageDiv.appendChild(textDiv);
    }

    this.conversationLog.appendChild(messageDiv);
    this.conversationLog.scrollTop = this.conversationLog.scrollHeight;
  }

  addEvent(eventName, data) {
    const eventDiv = document.createElement('div');
    eventDiv.className = 'event-entry';

    const timestamp = new Date().toLocaleTimeString(undefined, {
      hour12: false,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      fractionalSecondDigits: 3,
    });
    const timestampSpan = document.createElement('span');
    timestampSpan.className = 'timestamp';
    timestampSpan.textContent = timestamp;

    const nameSpan = document.createElement('span');
    nameSpan.className = 'event-name';
    nameSpan.textContent = eventName;

    const dataSpan = document.createElement('span');
    dataSpan.className = 'event-data';
    dataSpan.textContent =
      typeof data === 'string' ? data : JSON.stringify(data);

    eventDiv.appendChild(timestampSpan);
    eventDiv.appendChild(nameSpan);
    eventDiv.appendChild(dataSpan);

    this.eventsLog.appendChild(eventDiv);
    this.eventsLog.scrollTop = this.eventsLog.scrollHeight;
  }
}

// Initialize when DOM is loaded
window.addEventListener('DOMContentLoaded', () => {
  new VoiceChatClient();
});
