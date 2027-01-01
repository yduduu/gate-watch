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

Claude wrote the code and often offered options. These ideas started with me, usually because I knew my family, our gate or our dog.

| My idea | What it became |
|---|---|
| Look for another way when the AI said to buy a sensor | Reading the camera we already owned |
| "Open a little so people can walk in" is different from open | Separate gate positions instead of just open or closed |
| Stay quiet unless the gate has been open for a few minutes | The alert delay |
| Ask how I would know, from another city, that it had stopped | The status check and the stop warning |
| Less manual testing and teaching | The program learns new lighting by itself |
| Turn the script into an app people would enjoy opening | The Mac app |
| Make our poodle, Peewee, the guard | Her mood shows the state of the gate |
| Match the scene to a real gate and how it slides, and add her real toys | The animated scene, with toys that react |
| Put the camera app's useful functions in the same window | Live view, photo and recording |
| A web page with a Home Screen shortcut, so it feels like an app | The phone page for my parents |
| Notice a person, not only an open gate | A night check for someone inside the yard (still being tested) |
| Someone could come in another way, so look at the whole picture | That check uses both camera lenses, not just the gate area |

Some important parts were not my ideas. The camera protocol came from two open-source projects. Claude suggested the night-hours option, the gate photo on alerts, the buttons under them and the bedtime check, and I chose to add them.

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
