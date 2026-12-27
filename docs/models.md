# ChatGPT and Claude

Which model answers what, and the bigger jobs he hands over.

[All pages](README.md)

## ChatGPT and Claude together

The route is how demanding a request is; then Jarvis picks which plan answers it:

1. **By name.** "Ask Claude to...", "use ChatGPT for this: ..." always goes where you said.
2. **By preference.** Each route's `prefer` in `config.yaml`: `chatgpt`, `claude` or `balanced` (whichever has more left).
3. **By what's left.** Once a plan is 97% used (`claude.switch_at`), its requests go to the other
   one if that has more left. Usage is read from Codex and Claude Code every ten minutes or so,
   which uses none of your allowance.
4. **Mostly Opus.** Sonnet takes everyday chat, where the quickest answer wins, and Opus nearly everything else. You can name
   Fable for a route too. It has a weekly limit of its own, on the plans that include it, so without it, or once 97% of that
   limit is used, Sonnet (for quick answers) or Opus (for the rest) stands in for it.
5. **If one fails.** Limit reached, signed out, not installed or not answering: the other one answers instead, and Jarvis
   mentions once that yours is used up or signed out.

Ask "how much usage do I have left?" to hear both. The HUD and the debug log show the model that
answered. Using the mouse and keyboard on your screen goes to Claude Opus even past that 97%; ChatGPT
steps in only if Claude can't answer. Change it under `actions: screen:`.

Claude runs through the official Claude Code with your own sign-in, which Jarvis never sees, and it
counts towards your normal Claude limits. Your own Claude Code settings, plugins and connectors are
left out. Jarvis uses Sonnet and Opus, never Haiku, including for web searches. Claude can search the web for an answer, and on the coding route can write files in
`workspace/`, but it can't run commands. As with ChatGPT, each person needs their own account.
If you have paid usage credits turned on for Claude, requests past your limit could use them.

Without Claude Code, or with `claude.enabled: false`, everything goes to ChatGPT.

## Choosing models: `config.yaml`

Routes map a kind of request to a model. Change a model by editing one line, no code.

| Route | ChatGPT | Claude | Goes first | Used for |
|---|---|---|---|---|
| chat | `gpt-6.2-sol`, low | Sonnet, low | Claude | small talk, quick facts |
| pc | `gpt-6.2-sol`, low | Opus, low | Claude | doing things on the PC and in Outlook |
| screen | `gpt-6.3-astra`, low | Opus, low | Claude | questions about what you can see (set under `screen_help:`) |
| board | `gpt-6.2-sol`, low | Opus, low | Claude | explaining something with a drawing (set under `whiteboard:`) |
| writing | `gpt-6.3-astra`, low | Opus, medium | Claude | emails, summaries, explanations |
| coding | `gpt-6.3-astra`, medium | Opus, medium | Claude | code and scripts (can write files in `workspace/`) |
| reasoning | `gpt-6.3-astra`, high | Opus, high | Claude | maths, planning, hard decisions |

- The **router** is one quick call to Claude Sonnet (or `gpt-6-luna`) that reads the route descriptions and picks
  one. Set `router.mode: rules` to skip it and save a call.
- **Keywords** force a route: say "think hard about..." to go straight to reasoning.
- Add a route by adding a block with a `description` and `model`. The router picks it up.
- Effort can be `low`, `medium`, `high`, `xhigh` or `max`. Higher is smarter, slower and
  uses more of your plan.

## Research in the background

| Say | What happens |
|---|---|
| "Look into the best padel rackets under 100 dinars and have it ready", "Research how sugar taxes work", "Look into that" | Claude, or ChatGPT if that is the one you have, searches and reads the web for a few minutes while you carry on |
| "How's the research going?" | How far he has got, or the answer if it's done |
| "Open the report", "Open the report on padel" | The whole report in your browser, with links to its sources |
| "Cancel the research", "Try the research again" | Stops it, or has another go at one that failed |

When it's done he gives the answer in two sentences. He waits with that while you're in a game, away or have muted him, and in the quiet hours
(`quiet_from` and `quiet_until` under `headsup:`). One runs at a time, and up to three more wait their turn. If you close Jarvis in the middle, he
starts it again next time.

It uses your Claude plan, or your ChatGPT plan if that is the one you have or Claude's is used up, and stops itself after 20 minutes or 40 look-ups. After eight in a day, or once 90% of the plan is used,
he asks first. The research can only search and read web pages: it can't open, send or change anything, whatever a page says. It is given your
question and your town, not your notes or what he knows about you. A link is kept only if it really came up in the search. Reports are
kept in `workspace/research`. Settings are under `research:` in `config.yaml`.

## Your Claude skills

| Say | What happens |
|---|---|
| "Use my flashcards skill on this", "Run essay feedback on my history essay" | Claude runs that skill in the background while you carry on |
| "Humanize my essay", "Humanize my physics IA and grade it" | The same, when you have skills whose names say they do that, such as humanizer and ia-grader |
| "Let me teach you a skill", "Learn a new skill called flashcards: turn my notes into questions with short answers" | He asks what is missing, shows you the skill and keeps it on your yes |
| "Change my flashcards skill so that there are only ten", "Forget my flashcards skill" | Changes or deletes one you taught him. "Undo that" brings it back |
| "When I say polish my essay, use my humanizer skill and then my grader skill" | From then on "polish my essay on Othello" does that. "Forget what I mean by polish my essay" ends it |
| "What skills can you use?" | How many there are, with the list on the display |
| "How's the skill going?", "Cancel the skill", "Try the skill again" | How it is going, stops it, or has another go |
| "Open it", straight after he says it's done, or "Open what the skill made" | Opens what it made |

No skill comes with Jarvis: he uses the ones you have. A skill is a set of instructions for Claude on how you like something done. Those in your
Claude account come through Claude Code by themselves. One you teach him holds what you said, word for word, and goes in `.claude/skills` in your
home folder, so it works in Claude Code as well. If you say "this" while teaching, the text you have highlighted goes in as an example.

They run just as they are written, with your files, scripts, Chrome and connectors.
"This" is the text you have highlighted. When a skill has a question he asks it aloud, and what you say next is the answer. Your own files are left
as they are and copies are worked on, unless you ask for the file itself to be changed. Each job has a folder in `workspace/skills`. Claude Code's
auto mode decides what may be done without asking, and refuses what is risky or wasn't asked for. Skills need Claude.
One runs at a time, and closing Jarvis stops it. Settings are under `skills:` in `config.yaml`.

## Your ChatGPT plugins

| Say | What happens |
|---|---|
| "Use my Google Drive plugin to find my extended essay", "Ask ChatGPT to check my Gmail" | ChatGPT does it with that plugin in the background while you carry on |
| "What plugins can you use?" | How many there are, with the list on the display |
| "How's the plugin going?", "Cancel the plugin", "Try the plugin again", "Open it" | As with skills |

These are the plugins you have added in ChatGPT or Codex, with the apps connected to your ChatGPT, such as Gmail, Google Drive and GitHub.
They come through the Codex CLI. Plugins that control the browser, like Chrome, only work
inside the ChatGPT app. Reading just happens. Before a connected app sends, adds, changes or
deletes anything, he says what it is about to do and waits for your yes; no answer in ten minutes is a no. Each job has a folder in
`workspace/plugins`, and settings are under `plugins:` in `config.yaml`.

## Your Claude projects

Work on your [Claude projects](https://code.claude.com/docs/en/claude-projects) through Jarvis. List each one under
`projects:` in `config.yaml` with the session link of its main conversation, then:

- **Ask:** "How's the Website project going?", "What's waiting on me in the Website project?", "Any updates on my
  projects?" He reads a copy of the conversation, so asking never changes anything there.
- **Send:** "Tell the Website project to fix the login page." He reads it back and sends it when you say yes. For
  the next ten minutes, "tell them to use blue" goes to the same project.
- **Start something new:** "Start a new thread that adds a contact form to the Website project." He reads it back,
  and on your yes it goes to the project, where Claude starts on it. With one project linked you needn't name it.
- **Open it on the display:** "Open project Website" shows its progress, the time since the last update, what waits on
  you, the running threads, what comes next and suggestions. It opens at once from his last reading, says how old that
  is, and reads the project again, which takes about a minute. `screens: false` turns this off.
- **See an idea first:** "Show me what suggestion two would look like" draws a short moving preview in two or three minutes.
  Nothing is built until you say yes. Then he tells the project to build it. "Make it blue" or "draw it another way"
  draws it again.
- **Answer a thread:** "Give the login thread permission", "Tell the login thread to use blue", "Open the login thread".
  An answer in words is read back and passed on. Merges, permission prompts and sign-ins only count when you press them
  yourself in Claude, so for those he opens the thread.
- **Link another project by telling him:** "Link project Physics", and paste the session link after it.
- **Hear back:** after sending, he looks for the answer for about 20 minutes and says it when it comes.
- **Old links:** now and then a project gets a new main conversation, and the old one keeps answering with old news.
  When the newest message there is over three hours old he says how old it is, and if a message he sends gets no
  answer he says the link may be out of date. Ask Claude in that project for its session link and put it in `config.yaml`.
  For Jarvis's own project, use `Jarvis: auto` instead: he reads the link from `project_links.yaml` on GitHub, which
  Claude in the project changes when its conversation is replaced.

It needs Claude Code signed in on this PC with the account that owns the projects, and it uses that plan. Claude
marks messages sent this way as automated: the project acts on them, but they don't count as your approval for steps
it asks you to confirm, such as merging. Give those in the Claude app.

### Jarvis suggests his own improvements

Link Jarvis's own project (listed as `Jarvis`) and he speaks up when you get stuck: "Might I suggest this to the
Jarvis project, sir?" Say yes and he sends it what happened, so Claude there can improve him.

- **When he offers:** after an unexpected error or a complaint ("why do I have to say that to you?"), or after two
  milder signs within five minutes: asking again, correcting him, sighing at him, or him saying he can't or the same thing twice. He won't offer while
  another question is waiting, more than once in ten minutes, or for two hours after a no. Usage limits and being signed out don't count.
- **Answering:** "yes", "no", or "yes, and say it should learn my friends' names". "What would you send?" puts the
  report on the display first. Say anything else and he drops it.
- **Asking yourself:** "suggest that to the project", "report a problem" or "report a problem, you keep getting it wrong", any time.
- **What is sent:** your last few requests as he heard them, the steps he took, any error, and what he answered.
  He doesn't guess at the cause. Emails he opens or reads out of Outlook are left out, but your own words and his
  other answers are sent as they were (long ones cut short).

Turn it off or change it under `suggestions:` in `config.yaml`.

## Honest limits

- **It uses your ChatGPT usage limit.** Since December 2026, ChatGPT and Codex share one
  allowance on Plus, Pro and Business. Every Jarvis request (and every router call) counts.
  Plus has a five-hour and a weekly limit. Check with `codex` then `/status`. Keep the cheap
  models on chat and save Astra for the reasoning route.
- **It's slower than the ChatGPT app.** Each request starts a Codex run, so expect a couple
  of seconds before the answer plus model thinking time. Jarvis says a short "On it" for
  slow routes. Use `router.mode: rules` to cut one call out.
- **Codex is an agent made for coding and everyday work**, so it can read files and run
  commands. Jarvis runs it with a read-only sandbox for normal answers and only lets the
  coding route write inside `workspace/`.
- **Your account, your use.** You sign in with your own ChatGPT account through OpenAI's
  official client, which is the supported way to use the plan. OpenAI's Terms of Use say
  not to share your account or credentials, not to get around rate limits, and not to
  extract output automatically. So keep this personal: don't share your login
  (`~/.codex/auth.json` is effectively your password), don't run it as a service for other
  people, and don't loop it to bulk-generate content. If that's what you want, use an API key.
- Model names change. If a model stops working, run `codex debug models` and update
  `config.yaml`.
