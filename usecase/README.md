# Practice and demo scripts

Each script is one everyday job, done with the keyboard only and by listening. Use them to test Svara TalkBack or to show it to people.

| Script | What it shows | Time |
| --- | --- | --- |
| [1. Word](1-word.md) | Read a letter and write in it | 2 minutes |
| [2. Excel](2-excel.md) | Check the month's money, hear hidden numbers | 2 minutes |
| [3. PDF](3-pdf.md) | Read a bill, and a scanned page that is only a picture | 2 minutes |
| [4. YouTube](4-youtube.md) | Find a song and play it | 2 minutes |
| [5. Bank form](5-bank-form.md) | Fill in a form, get the password wrong, fix it | 2 minutes |
| [6. Languages](6-languages.md) | Hindi, Tamil, English and a mix | 1 minute |

**Short of time?** Show 3, 2 and 4, in that order.

## Get a computer ready

Do this once, the day before, with somebody who can see the screen.

1. **What it needs:** Windows 10 or 11, Word, Excel, Chrome, speakers, and the internet for YouTube.
2. **Get Svara TalkBack:** the easiest way is [a pendrive](../README.md#on-a-pendrive-for-any-computer), with nothing to install.
  Otherwise follow [Set up](../README.md#set-up).
3. **Make Chrome the default browser:** Windows Settings, Apps, Default apps, Google Chrome, Set default. Set it for `.pdf` too.
4. **Put the practice files in Downloads.** On the pendrive, double-click `3 Copy practice files to Downloads`.
  Without a pendrive, use PowerShell in the project folder. This also puts Svara TalkBack on the desktop:

```powershell
Copy-Item usecase\files "$HOME\Downloads\Practice" -Recurse
Copy-Item "SvaraTalkBack\Svara TalkBack.lnk" ([Environment]::GetFolderPath('Desktop'))
```

5. **Close other screen readers,** such as JAWS, NVDA or Narrator. Two at once talk over each other.
6. **Open `4 Scanned report.pdf` once** with Svara TalkBack on and the internet connected. Chrome downloads its text reader the first
  time, and until then it says "Couldn't download text extraction files".
7. **Open the Word and Excel files once.** If a yellow "Protected View" bar shows, choose Enable Editing.

## Start every script like this

| Press | You hear |
| --- | --- |
| Double-click **Svara TalkBack** on the desktop, or **1 Start Svara TalkBack** on the pendrive. Wait about 20 seconds | The window you are in |
| **Windows+D** | The desktop |
| **Windows+R**, type `shell:downloads`, **Enter** | "Downloads" |
| Type `practice` without stopping, then **Enter** | "Practice", then "1 Letter" |

Now you are in the practice folder. In each script you press the file's number, then Enter.

## Keys to remember

| Key | What it does |
| --- | --- |
| **Control** | Stop talking |
| **Caps Lock+Up arrow** | Read this line again |
| **Caps Lock+Down arrow** | Read everything from here |
| **Caps Lock+T** | Where am I? Says the window's name |
| **Alt+F4** | Close this window |
| **Caps Lock+Q**, then **Enter** | Turn Svara TalkBack off |

On a laptop without a separate number pad the same keys work. All the keys are in the [main README](../README.md#controls).

## Tips for showing it

- Turn the screen away from people for the first minute. Let them only listen, then show the screen.
- Press Control before you talk, so the voice does not talk over you.
- Practise on the same computer and speakers you will use.
- To begin again, delete the Practice folder in Downloads and copy it again.

## Do not show these

- **Filling in PDF forms:** Chrome does not tell Svara TalkBack about the boxes.
- **WhatsApp, Gmail, Outlook, Teams and Zoom:** not tested yet.
- **A real bank account:** use the practice page.

## Write down what goes wrong

| Script and step | Key pressed | What you heard | What you expected |
| --- | --- | --- | --- |
|  |  |  |  |
