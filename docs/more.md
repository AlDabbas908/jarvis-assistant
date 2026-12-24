# More

What has no page of its own yet.

[All pages](README.md)

## His name, voice and colours

He comes as Jarvis, in gold. Each of these can be yours, in his settings under **Name and style** or by asking. They are kept in
`settings.yaml`, so an update leaves them.

- **Name.** "Call yourself Nova", or "what else can I call you?". It counts from his next start, and then "Hey Nova", "Nova, open my email"
  and everything he says and shows go by it. One or two words in English letters. Friday and Ultron are taken by his other two
  selves, and Claude and ChatGPT by the assistants he works with. "Call yourself Jarvis" goes back.
- **Which names he hears well.** Any name but Jarvis uses another small wake word model (18 MB, downloaded once, Apache 2.0). Tried with
  four made-up voices each: Nova, Atlas, Orion, Juno, Jasper, Winston, Oliver and Edison were heard four times out of four, Aurora three, Sterling
  two and Athena one. Max, Sage and Echo were heard too, but are everyday words, so say "hey" first. The settings page says how
  well a name should do. It has not been tried with a real microphone yet. If the model can't be downloaded he goes by "Hey Jarvis" and says so.
- **Who is there.** Jarvis, Friday or Ultron: "always be Ultron", "make Friday my default assistant", or **Who is there** in the settings.
  They come at once, and are there again each time he starts (`starts_as` in `config.yaml`). "Hey Friday" and "Hey Ultron" then wake them
  through a small wake word model too, and "Hey Jarvis" still wakes whoever is there. "Switch to Jarvis" brings him until the
  next start, "switch back" returns to your choice, and "always be Jarvis" makes him the usual one again. In a try with four made-up voices
  "Hey Friday" was heard four times and "Hey Ultron" three. Jarvis's entrance is not played when one of the others is there from the start.
- **Voice.** Twelve, British and American; each can be heard before you take it. "Use Emma's voice", "try another voice", "use an American
  voice", "which voices do you have?", "go back to your usual voice".
- **Pace.** "Talk a bit slower", "talk faster", "set your pace to 1.3".
- **Colour.** Seventeen, or any other from the colour picker. "Always be violet", "keep this colour". "Go violet" alone still lasts until he starts again.
- **What keeps saying Jarvis:** his window's title and icon, his folders and files, and the small strip on the lock screen.

## Without a microphone or a mouse

> "Turn on captions." "Make your text bigger." "High contrast." "Move less." "Show me your keyboard shortcuts."

Everything on his screen works by typing and from the keyboard alone. Say these or type them; he remembers each one, and his
look stays as it is until you ask.

- **Typing:** just start typing, wherever you are on his screen. Without a microphone the request box is always there.
- **Keys:** press **?** for the list. Tab goes from button to button, F6 from one part of the screen to the next, Escape stops
  him or closes what you are in, Alt with the left and right arrows turns the cards, and the arrows turn a 3D model or the globe.
- **Captions:** what he says is written along the bottom as he says it. With his voice muted they stay empty, as his whole
  answer is on the screen anyway. Captions over a game are another thing: see Game mode.
- **Text:** 125, 150 or 200 percent of its usual size. "Normal text size" goes back.
- **Contrast and movement:** if your computer is set to more contrast or less movement, he follows it by himself. "Normal contrast"
  and "move normally" put his usual look back even then.

They are on his settings screen too, under "Easier to see", and kept in `settings.yaml` under `hud: easy:`.
