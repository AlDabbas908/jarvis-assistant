# More

What has no page of its own yet.

[All pages](README.md)

## Lesson notes from an iPhone or iPad

With Jarvis running in voice mode on the computer, say or type “take notes on this lesson” on his paired page.
Ask your teacher first. Choose a subject or leave it blank, tap **Start** and allow the microphone.
**Keep the page open and the screen on.** Jarvis stays quiet. Use Mark for an important point, Pause to stop
the microphone, Resume to continue and Stop to finish. Keep the page open until the last piece arrives.

Only the page supplies sound. Numbered pieces of about 20 seconds wait in memory if Wi-Fi drops.
After two minutes offline the microphone pauses. Keep the page open and tap **Retry upload** when back online.
A reload loses unsent sound. Reopen the same page and tap Resume or Stop. The notes flag gaps.
The computer turns sound into words locally and writes the notes as below. Neither side saves sound.
The usual lesson time limits still apply, even offline.

## Notes from a call

Bring the Zoom, Teams, Discord or browser call window to the front and say **“Take notes on this call.”**
Jarvis starts only when you ask at this computer. **Tell the others I'm taking notes.** He reminds you on the
card and keeps a sign up while he listens. He stays silent. For Discord, have Jarvis leave the call as a bot first.

- **Windows 10 version 2004 or later** supplies the sound from that program and its child processes. Other
  tabs in the same browser can be heard too. Pause music and other tabs first. Headphones help keep the
  microphone clear. He puts “you” and “them” in time order and doesn't guess which other caller spoke.
- **On a Mac** he hears only the microphone and tells you so. With headphones he may miss the other side entirely.
- **“Hey Jarvis, stop”** or closing that window ends the notes. Leaving a meeting or closing a tab can leave
  the window open, so say stop then. Locking the computer or muting Jarvis's microphone also ends the notes.
  The lesson time limits apply too.
- **“Open my call notes”** shows one page covering the topic, decisions, who does what by when and open questions.
  Look in `Calls` under the lesson notes folder. Check names and dates before relying on them. For agreed future
  dates he offers once to add them to your calendar. Check the dates on the private card and answer at the
  unlocked computer while that card is open. Entries last 30 minutes and a day
  without a time starts at 09:00. **“Email my call notes to Nila”** is a separate request with a separate yes.
  Jarvis attaches only the unchanged page he wrote. If you've edited it, check and attach it yourself.
- Jarvis turns sound into words locally without saving audio. He treats callers' words as information only.
  The text goes to Claude or ChatGPT to write the page. The temporary transcript in `workspace/.jarvis_lessons`
  is deleted once the page is saved. If writing fails, say “Try the call notes again”.
  Choose a private folder under `lessons` in `config.yaml`. Set `lessons.call_notes` to `false` to disable call notes.
