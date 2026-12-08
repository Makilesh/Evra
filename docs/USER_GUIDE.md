# Evra user guide

This guide is for people who want to use Evra, not build it. You do not need to know how to
program. You do need to type a few lines into a window once, and the guide shows you which.

## 1. What Evra does

Evra records your calls on your own PC, turns the speech into text, and writes a meeting note. It
listens to your microphone ("You") and to the sound your PC plays ("Them"), so it works with any
call app. It does not join the call.

Every point in the note shows the words it came from. Click the time beside a point and Evra
jumps to that moment in the transcript. You can also ask questions about one meeting, or about all
of them.

What stays on your PC: the recordings' text, your notes, your chats and your name. There is no
account and no cloud. The AI models run on your PC. The only things Evra downloads are the models
and the AI engine, when you press **Set up**.

## 2. Installing

You will type commands into a window called PowerShell. You paste them and press Enter. You do
this once. Evra needs Windows 11.

### Install three programs

You need Git, uv and Node.js 24. Install each from its official page, or use the winget lines
below.

| Program | What it is for | Official page | winget line |
| --- | --- | --- | --- |
| Git | Fetches Evra | git-scm.com/downloads | `winget install --id Git.Git -e` |
| uv | Sets up Evra's Python for you | docs.astral.sh/uv | `winget install --id astral-sh.uv -e` |
| Node.js 24 | Builds Evra's window | nodejs.org/en/download | `winget install --id OpenJS.NodeJS.24 -e` |

If you use a download page, run the installer and accept the standard choices. If you use winget,
paste each line into PowerShell (next step), one at a time.

When all three are installed, close PowerShell and open it again. Windows only notices new
programs in a new window.

### Open PowerShell

1. Press the Windows key.
2. Type `PowerShell`.
3. Press Enter.

A window opens with a line ending in `>`. That is where you paste commands.

To check the programs, type these three lines, one at a time. Each should print a version
number.

    git --version
    uv --version
    node --version

The last one should start with `v24`.

### Get and start Evra

Paste these lines one at a time. Wait for each to finish before the next.

    git clone https://github.com/Makilesh/Evra.git
    cd Evra
    uv sync
    npm ci --prefix frontend
    npm --prefix frontend run build
    uv run evra run

The first three-to-five lines download and build things. This can take several minutes. The last
line opens the Evra window.

`git clone` makes a folder called `Evra` inside the folder PowerShell was in. Remember where. If
you did not change anything, that is your user folder (`C:\Users\<your name>`).

### Smart App Control

Windows has a feature called Smart App Control. It can stop the small helper programs that `uv`
uses, so `uv run evra run` may fail with a message about a blocked app.

Try this instead. It is the same command, written another way:

    uv run python -m evra run

If Windows also blocks the project's own Python (the file `.venv\Scripts\python.exe`), the only
fix is to turn Smart App Control off: Windows Security, then App & browser control. On some
versions of Windows you cannot turn it back on without resetting Windows. Think about that before
you switch it off.

### Open Evra again next time

1. Open PowerShell.
2. Go to the Evra folder. If you installed it in your user folder, type `cd Evra`. Otherwise type
   `cd` and then the path to the folder.
3. Type `uv run evra run` (or `uv run python -m evra run` if Windows blocks the first).

You do not need to build again.

## 3. First run

The first time you open Evra, a welcome card covers the window. It has four screens.

### Welcome

The card says Evra writes the notes for your calls and lists three steps: tell Evra your name,
check your microphone, and set up the AI that writes your notes. Press **Get started**.

### Your name

The screen asks "What should Evra call you?" Evra offers your Windows name. Keep it or change
it. It stays on this PC, and you can change it later in Settings. You can also pick the theme
here (Light, Dark or Match Windows). Press **Continue**. **Back** goes to the screen before.

### Your microphone

The screen asks "Can Evra hear you?" Pick your microphone in the list, then say a few words as
you would on a call. A level meter moves, and Evra says "Evra hears you." Nothing is recorded in
this step.

If Evra says it has not heard anything, check that the microphone is not muted, or pick another.
If it says it could not open the microphone, pick another, or press **Open microphone settings**
to check that Windows lets desktop apps use it.

### Set up the AI

The setup page ("Set up Evra") first looks at your PC and shows its graphics card, memory and free
disk space. Then it lists the setups, and marks one "Suggested for this PC". Each one shows what
it downloads.

| Setup | What it means | Download |
| --- | --- | --- |
| Best | The larger model, with the most reliable answers about your meetings. | about 9.9 GB |
| Light | A smaller model: notes close to Best's, but less reliable answers. | about 5.2 GB |
| Transcripts only | Record and read transcripts on this PC. No AI notes or answers until you add a model. | about 0.7 GB |

The sizes are from the README. The page shows the exact size for your PC. A setup that does not
fit your PC says why, for example that it needs more graphics memory, or that you have no
graphics card for AI.

What gets downloaded:

- Speech models: they turn what is said into text.
- The AI engine, only when your PC does not already have Ollama version 0.34.4 or later.
- The note model, which writes each note and answers your questions.
- A search model, which finds the meetings that answer a question. (The two AI setups include it.)

Press the button named after the setup, for example **Set up Best**. A progress page shows each
download, its size and the time left. When it finishes, Evra checks that the models run. Then it
says "Evra is ready" and **Start using Evra** opens the app.

**Stop** pauses the download and keeps what was fetched. **Resume** carries on from there. If the
connection drops, try again: finished files are kept.

**Set up later** skips this step. Evra then records and transcribes, but writes no notes until
you set up a model (Settings, then AI models).

If your PC would write notes faster with Light, Evra offers **Switch to Light** at the end.

### Your own Ollama or Evra's own copy

Evra needs the Ollama AI engine. The setup page's "AI engine" row says which one it will use.

- If you already run Ollama (0.34.4 or later), Evra uses yours and adds its models to it.
- If Ollama is installed but not running, the page says so. Start it and press **Check again**
  to use yours.
- If you have none, or an older one, Evra installs its own copy. Only Evra uses it. It runs on
  this PC and closes when Evra closes.

## 4. Recording a call

The left side of the window is the rail. At the top is the **Record** button. Meetings are listed
below it, and the microphone list sits at the bottom.

1. Open your call in your usual call app.
2. In Evra, check the **Microphone** list. "Windows default" uses whatever Windows uses. Evra
   remembers the one you pick. You cannot change it during a recording.
3. Press **Record**.

While recording, the button turns into a timer with **Stop**. Two level bars, **You** and **Them**,
show that both sides are heard. The meeting opens with its transcript growing line by line.

Tell the other person you are recording the call.

### Wear headphones

On laptop speakers your microphone also hears the other person, so their words may show up twice.
Headphones or earbuds avoid this. Evra does not remove echo yet.

### Type your own notes

Open the **My notes** tab during the call. Type a note and press Enter for the next one. Each
line is stamped with the time you typed it. One line is one note. When
the note is written, Evra links each line to what was being said and expands the topics you
noted. Click a time to jump to that moment in the transcript.

### Stop

Press **Stop**. The button says "Stopping…" and then "Writing note…". The note appears once, when
it is complete. A long call takes longer. A one-hour call on the processor alone can take around
fifteen minutes. With a graphics card it is usually a minute or two.

You can read the **Transcript** tab and use **My notes** while the note is written.

If Evra closes during a recording, the meeting keeps its transcript up to that point and says
when it stopped.

## 5. Reading a note

Select a meeting in the rail. Its page has four tabs: **Note**, **Transcript**, **Ask** and
**My notes**. Use the left and right arrow keys to move between tabs.

For a 1:1, the note has these sections. A section with nothing in it is left out.

- Summary
- Discussion
- Decisions
- Action items
- Open questions
- For next time

### Citations

The column headed "Where it came from" shows the transcript lines behind each point, with their
times. Click a time and Evra opens the **Transcript** tab at that line. Points that came from
your typed notes say "From your notes".

Evra checks every point against the transcript. A point it cannot check is dropped, not shown. The
box at the top right says "Written on this PC", how many points were checked, and how many were
removed by the check.

### Done boxes

Each action item has a Done box. Tick it when the job is finished. Ticks survive if the note is
written again.

### Rename a meeting

A new meeting is called "Recording …" and a note usually gives it a better title. To change it,
press the pencil next to the title, type the new name, then press Enter. Escape keeps the old name.

### Say who a 1:1 was with

Under the title is a line with the date, then "1:1". Press **Add who it was with**, type a name,
and press Enter. From then on that name replaces "Them" in the note and on the Promises page. Evra
suggests names you have used before.

Once a person is set, two small links appear when you edit the name:

- **Rename Priya everywhere** changes their name in every meeting.
- **Remove Priya from all meetings** asks first. They then show as Them again.

### Write the note again

If a note has not been written, a **Write note** button is on the Note tab. If it failed, the page
says why and shows **Retry**. If part of a long call could not be read, the page says "Part of this
note is missing" and offers **Try again**. When the cause is Ollama or the models, the message tells
you what to do; the Troubleshooting table below lists them.

### Copy the note

**Copy as Markdown** is beside the tabs once a note exists. Paste it into any other app.

## 6. Ask a meeting

Open a meeting and choose the **Ask** tab. You can ask once the recording has ended and the note is
written.

Type a question and press **Ask**, or press one of the buttons:

- What did I promise?
- What did they promise?
- What did we decide?
- What's still open?

Every answer sits beside the transcript lines it came from. Click a time to jump to the line. If
the meeting says nothing about it, Evra answers "Not discussed in this meeting." If an answer could
not be checked against the transcript, Evra does not show it and says so. A very long call is read
in the parts that match your question, and Evra tells you that.

If an answer fails, press **Ask again**.

## 7. Promises

Choose **Promises** in the rail. The number beside it is how many promises are open. The page is
called "Open promises". It lists action items from all your 1:1s, in two sections:

- You promised
- They promised

For each one:

- Tick the box (the Done button) when it is done. A short **Undo** is offered.
- Press **Not a promise** to set it aside. **Undo** is offered here too.
- Click the time to open that meeting at that moment.

Items you set aside collect in a **Set aside** section, which you can show with **Show** and hide
with **Hide**. **Put back** returns one to the list.

If there are none, the page says "No open promises. Action items from your 1:1s show up here until
you tick them done."

## 8. The Assistant

The Assistant is a chat about your meetings, or about anything. Open it by pressing **Assistant** in
the rail, or Ctrl+J. It needs an AI model. If none is set up, the page offers **Set up AI models**.

You can ask once a recording has ended and its note is written. Only one answer is written at a
time.

### My meetings or General

Beside the question box is a switch called "Ask in".

- **My meetings** answers from your notes and transcripts. It shows lists (such as your open
  promises) as rows, and answers topic questions as checked points that cite the meeting. If it
  cannot tell what you mean, it asks you back ("Who do you mean?", "Which dates?", "Which
  meeting?"). If your meetings have nothing on it, it says so and offers **Ask in General**.
- **General** is a plain chat with the same local model. It does not use your meetings or the web,
  and its answers are labelled "General · not from your meetings or the web".

Use the left and right arrow keys on the switch to change sides.

### Starters

A new chat shows buttons for things worth asking, when Evra has what it needs:

- What did I promise this week?
- What's overdue?
- What did we decide last week?
- Catch me up on (a person)
- What's still open from my last 1:1 with (a person)?

In General, the starters are "Draft a short agenda for a 1:1" and "Explain something in plain
words".

### Slash commands

Type `/` at the start of the box to see commands. Use the up and down arrow keys and Enter to pick
one, or keep typing.

| Command | What it does |
| --- | --- |
| `/promises` | Your open promises, both ways |
| `/week` | This week's decisions, promises and open questions |
| `/catchup` | Catch me up on someone |
| `/general` | Ask once in General |

### Sending, stopping and changing an answer

Enter sends. Shift+Enter starts a new line. A question can be up to 2,000 characters.

While an answer is written, **Send** becomes **Stop**. Press it, or press Escape, to stop. The
answer says "Stopped".

Under the last answer in a General chat are these buttons:

- **Copy**
- **Regenerate**: write it again
- **Shorter**
- **More detail**

Lists and meeting answers also have a **Steps** link that shows what Evra read and checked.

### Chats

Evra keeps your chats. Press **Chats** at the top to open the list (it is a column on a wide
window, a panel on a narrow one). Press **New chat** to start a fresh one.

- **Rename:** press the pencil beside a chat's title, type, and press Enter. Escape cancels.
- **Delete:** press **Delete chat**. The chat shows "Deleted" with **Undo** for five seconds. After
  that it is gone.
- **Don't save this chat:** a tick box under the question box of a new chat. Tick it before you
  send and the chat is kept in memory only, and marked "Not saved".

A long chat shows a note that Evra keeps a summary of its start. **Start a new chat with a
summary** carries on in a fresh chat.

### Start Ollama

If you use your own Ollama and it is not running, Evra tries to start it when the Assistant
opens, and says "Starting Ollama…". If it did not start, an answer shows **Start Ollama**. Press it
to try again. If that fails too, start Ollama from the system tray.

If the model is partly on the processor, Evra says answers will be slow.

## 9. Settings

Open Settings with the **Settings** button at the bottom of the rail, or Ctrl+comma. Close it with
the close button or Escape. Every change applies at once; there is no Save button.

- **Your name:** what Evra calls you.
- **Theme:** Light, Dark, or Match Windows, which follows your Windows light or dark mode.
- **AI models:** says what is set up and which engine runs it ("Evra's own AI engine" or "Ollama on
  this PC"). Press **Change setup** to open the setup page again. If none is set up, the button is
  **Set up AI models**. While a download is going, it is **Show setup**.
- **Note model:** the model in Ollama that writes each note. Pick another from the list. The
  recommended one is marked. This row is hidden when no AI model is set up. If the list is empty,
  press **Check again**.
- **Meetings folder:** where your meetings are kept. **Open folder** opens it in Windows.
- **About:** the version, and a reminder that there are no accounts and no analytics.

If you choose a model that your own Ollama does not have, Evra shows the command to fetch it, for
example `ollama pull gemma4:12b`. Paste it into PowerShell.

## 10. Keyboard shortcuts

| Keys | What they do |
| --- | --- |
| Ctrl+K | Search your meetings |
| Ctrl+J | Open the Assistant |
| Ctrl+, | Open Settings |
| Esc | Close Settings, or put a half-typed name back |
| Enter | In the Assistant, send the question; in a name box, save it |
| Shift+Enter | In the Assistant, start a new line |
| Esc (in the Assistant) | Close the `/` list, or stop the answer being written |
| Left and Right arrows | Move between the tabs of a meeting |

## 11. Troubleshooting

| You see | Do this |
| --- | --- |
| "Evra's AI engine isn't set up, or didn't start." | Settings, then AI models, then **Set up AI models**. If the engine will not start on this PC, choose Transcripts only for now. |
| "The download stopped because the connection dropped." | Try again on the setup page. Finished files are kept and a model carries on where it stopped. |
| A setup says "Needs … free on the disk." | Free up space on the drive that holds Evra's data folder, or choose a lighter setup. |
| "Ollama isn't running." (your own Ollama) | Start Ollama from the system tray, then press **Retry** on the note. |
| "The note model isn't installed." (your own Ollama) | In PowerShell, run `ollama pull gemma4:12b`, or choose another model in Settings. |
| "The note model isn't downloaded." (Evra's engine) | Settings, then AI models, then **Change setup**. |
| "That model runs in Ollama's cloud." | Choose a model on this PC in Settings. Evra only uses models that run here. |
| No microphone, or the wrong one | Pick it in the Microphone list. To see the names Windows gives your microphones, run `uv run evra capture-test 1 --list-devices` in PowerShell, in the Evra folder. |
| Windows blocks `uv run evra …` | See Smart App Control in section 2. |
| "This meeting is too long for a note. You can still ask about it." | The call is too long for the model's settings. Use the Ask tab or the Assistant. |
| "Nothing was transcribed, so there's no note to write." | Nothing was heard. Check the microphone and what the call app plays through. |
| Evra cannot reach its Python side | Close the window and start Evra again. |

### Where your data lives

Everything is in the data folder. Settings, then **Meetings folder**, shows its exact path and
**Open folder** opens it. When you run Evra from the folder you cloned, it is the `data` folder
inside the `.data` folder in the Evra folder. Your meetings, notes, chats and name are in a database file there. The
models are in that folder too, and they are large.

Today the sound is not saved, only the transcript.

### Back it up

1. Close Evra. Check that no Evra window is open.
2. Copy the whole `.data` folder (the Evra folder's own, not just `data` inside it) to a safe place, such as an external drive.

To restore, close Evra and copy the folder back in its place.

### Delete your data

Evra's window has no button to delete a meeting. It can delete a chat (Assistant, Delete chat). To
remove everything, close Evra and delete the `.data` folder. Evra starts fresh, with the welcome
card, next time. Deleting it also removes the downloaded models, so you will need to set up again.

## 12. Updating Evra

Open PowerShell and go to the Evra folder. Close Evra first. Then run these lines one at a time:

    git pull
    uv sync
    npm ci --prefix frontend
    npm --prefix frontend run build
    uv run evra run

`git pull` fetches the new version. The next three lines update what Evra needs and build the
window. Your meetings and settings are kept, because they live in the `.data` folder, which updates
do not touch.

Evra is in early development. It is for Windows 11 only, and runs from source for now.
