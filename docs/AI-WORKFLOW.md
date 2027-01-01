# How I worked with AI on this project

This was a small project to help my family, not a commercial product. It went from an idea to a working system on real hardware in one evening, and grew an app over the next day. An AI assistant, Claude, wrote almost all of the code. My job was to decide what to build, test it on the real camera and gate, notice what was wrong, and choose what to do next.

## Who did what

| Me | AI assistant |
|---|---|
| Defined the problem and the three gate positions | Wrote the Python program and launchers |
| Ran every step on the real camera, computers and phones | Researched the camera and existing open-source work |
| Reported exact errors, logs and screenshots | Read the errors and proposed fixes |
| Rejected answers that didn't meet the need | Built simulated cameras and automated tests |
| Decided when alerts should and shouldn't be sent | Pointed out trade-offs and security risks |

## Ideas that came from me

Claude wrote the code. These six ideas were mine, and each one changed what the project is for.

**1. Use what we already own.** The AI told me to buy a gate sensor. I asked for another way, because a camera was already pointing at the gate. That question is the reason this project exists.

**2. An alert should mean something.** People walk through our gate all day. If every opening sent a message, my family would soon ignore them all. I asked for alerts only after the gate had been open for a few minutes, and for "open a little" to count as its own position.

**3. Someone has to watch the watcher.** I study in another city. If no message arrives, is the gate closed, or has the program died? I asked how I would know. Now the program answers when asked, and an outside service can warn me if it stops.

**4. It has to fit my parents, not the other way round.** They won't learn a new system. I asked for something they could open from the Home Screen like any other app, in their own language, with as little testing and teaching as possible. That led to the phone page, the Chinese messages and the self-teaching.

**5. Show the answer, don't make people read it.** I made our poodle, Peewee, the guard. She wags her tail when the gate is closed, barks when it is open, looks worried when the camera is offline and sleeps when nobody is watching. You can tell the state of the gate before you read a word.

**6. Think about how someone would really get in.** A closed gate doesn't mean nobody is inside. I asked whether the program could notice a person climbing over. Then I pointed out that the camera can't see someone standing right outside, and that an intruder could come in another way. So the night check looks for people across both camera views, not just at the gate. It is still being tested and is not in this repository yet.

### What was not my idea

The camera protocol came from two open-source projects, credited in the README. Claude suggested immediate alerts at night, the photo and buttons on each alert, and the bedtime check. I chose to add them. Claude also worked out which mood Peewee shows for each state.

## Decisions that changed the project

### 1. "It can't be done" was not the final answer
The usual video ports, 554 and 8899, both refused connections. The AI concluded that its first design had failed and told me to buy a gate sensor. I asked whether there was any other way to make the program work. That led to the camera's own port, 8800, and to two open-source projects that had already documented the protocol.

**What I learned:** an AI's first "no" can be about one approach, not the whole goal.

### 2. A guess failed, so we checked the source
The camera rejected the username `admin`. The AI found someone with the same error whose camera used its device ID as the username. That failed too. Instead of guessing further, I opened the device login page in the camera's app and set the login there. The next error changed from "wrong username" to "wrong password", which showed we were on the right track.

**What I learned:** read how an error changes. It shows whether a fix moved you forward.

### 3. "Sent successfully" did not mean "received"
The first alert app passed a test, but I noticed that alerts didn't always show up on time on the iPhone. We moved to Telegram and kept the first service as a backup.

**What I learned:** test from the user's side, not only from the sender's log.

### 4. Fewer alerts made it more useful
The first version announced every movement. I suggested alerting only when the gate stays open for several minutes. The AI pointed out the cost: a short opening at night would go unnoticed. We added an option to alert at once during night hours.

**What I learned:** alert fatigue is a design problem.

### 5. It had to run without me
A laptop that leaves the house can't watch a gate. I asked to move it to a desktop that stays at home, which meant supporting Windows and starting automatically after sign-in.

### 6. Silence can mean two things
I asked how I could tell from another city whether the program had been closed. No alerts might mean the gate is fine, or that nothing is watching it. We added a `/status` command and an optional warning from an outside service when the program stops sending its regular signal.

**What I learned:** monitoring needs monitoring too.

### 7. The best machine is the one people are happy to leave on
The program worked on the family desktop, but that computer is needed for work and gets shut down. A working program still has to fit the people around it, so a small dedicated device is the next step.

### 8. I rejected a design and changed the tool
I wanted our poodle, Peewee, as the app's character. The AI's own 3D version looked wrong to me, so I asked for another way. I made the pictures in Gemini with prompts Claude wrote, and Claude cut them out and animated them. When the dog looked pasted in and too big, I said so, and the size, shadows and light were redone.

**What I learned:** say exactly what looks wrong, and use each AI for what it does well.

### 9. The obvious cause was not the cause
The phone page stayed black. The AI first suspected the Mac's firewall, which was in fact blocking it. Changing that wasn't enough. I passed on Safari's exact message, "the server stopped responding". The real cause was our own access rule from the day before, which let devices reach only the camera. We added one narrow rule for the page and kept the rest closed.

**What I learned:** when a connection hangs instead of being refused, check every layer that can drop it silently, including rules you wrote yourself.

## How I checked the AI's work

- **Real tests:** I moved the gate through every position and compared the alerts with what I saw.
- **Logs:** they showed two copies of the program running at once, which we then blocked.
- **Simulation:** tests cover five video formats, wrong logins, alert timing and an offline camera.
- **Licences:** the borrowed protocol work is credited, with its licence notices included.

## Keeping secrets out of the AI chat

The program asks for the camera password and bot token on the computer itself, so neither needs to be typed into the chat. Results are saved without them, so problems could be checked without sharing them. Screenshots need the same care, because they can show a password by accident.

## What I would improve next

- Measure accuracy over several weeks, in daylight, rain and at night
- Encrypt the saved password and token
- Move it to a small dedicated computer that can stay on all day
