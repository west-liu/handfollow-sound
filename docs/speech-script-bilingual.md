# 11.7 AI & Art Creative Meetup · 演讲稿（中英对照）
# Speech Script (Bilingual)

> 全程约 16 分钟。方括号是动作提示，不用念出来。
> About 16 minutes. Bracketed notes are stage directions — don't read them aloud.

---

## 0:00 开场 / Opening（2 分钟 / 2 min）

大家好，我是 West。
Hi everyone, I'm West.

今晚我不打算讲 AI 有多厉害。AI 有多厉害，你们刷手机就能看到。
I'm not here to tell you how powerful AI is. You can see that on your phone anytime.

我想讲的是另一件事：**当 AI 已经能把东西做出来，人还剩下什么活儿要干。**
I want to talk about something else: **when AI can already make things, what work is left for us.**

我准备了三样东西，都是我自己这几个月做的：
I brought three things, all made by me in the past few months:

第一个，用提示词写音乐。
First: writing music with prompts.

第二个，一个只有三个音的动机，怎么长成一首曲子。
Second: how a motif of just three notes grows into a track.

第三个，用我的手，同时控制声音和画面。
Third: using my hands to control sound and visuals at the same time.

三件事听起来不挨着，但它们是同一个问题的三个答案。
They sound unrelated, but they're three answers to the same question.

先说好：中间随时打断我。这个场子不需要安静，需要有人抬杠。
One rule: interrupt me anytime. This room doesn't need silence — it needs someone to push back.

---

## 2:00 第一件：提示词不是许愿，是编曲 / One: a prompt is not a wish, it's an arrangement brief（4 分半 / 4.5 min）

先说音乐。
Let's start with music.

很多人用 AI 写歌的方式是这样的：打开，输入"一首好听的电子音乐"，生成，然后失望。
Most people use AI like this: open it, type "a nice electronic track," generate, then feel disappointed.

问题不在 AI，在于你给它的那句话，本身就是一句废话。
The problem isn't the AI. The problem is that the sentence you gave it was empty.

[停顿 / pause]

我做的是反过来：**我不让它写歌，我让它给我素材。**
I do the opposite: **I don't ask it to write a song. I ask it for material.**

提示词在我这儿，不是许愿，是编曲说明。它必须说清五件事：
To me, a prompt is not a wish — it's an arrangement brief. It has to specify five things:

曲风、乐器、情绪、调式、速度。
Genre, instruments, mood, key or scale, tempo.

举个例子。我要一段邪门的、中东味道的舞曲。我写的不是"中东电子音乐"，我写的是：
For example. I wanted a strange, Middle-Eastern-flavoured dance track. I didn't write "Middle Eastern electronic music." I wrote:

底鼓，四四拍，干、硬、带金属质感；
Kick, 4/4, dry, hard, metallic;

达布卡和框鼓，仪式感，催眠；
Darbuka and frame drums, ritualistic, hypnotic;

乌德琴，干燥的、微分音的拨弦；
Oud, dry, microtonal plucks;

奈伊笛，气声很重的那种呜咽；
Ney flute, breathy, almost a wail;

再加一条失谐的模拟铺底，像坏掉的机器在呼吸。
Plus a detuned analog pad, like a broken machine breathing.

一层一层，分开要。
Layer by layer, asked for separately.

[指屏幕 / point at screen]

为什么必须分开？因为 AI 一次给你一整首的时候，它替你做了所有决定——而且做得很平庸。但你要它做单个乐器，它做得非常好。
Why separate? Because when AI hands you a whole track at once, it makes every decision for you — and makes them mediocre. But ask it for a single instrument, and it's excellent.

这就是第一件事的核心：**把创作拆成选择，把选择留给自己。**
That's the core of the first idea: **turn creation into choices, and keep the choices for yourself.**

这里有个很实际的坑，我踩过。你分开生成了好几层，叠在一起，发现它们对不上——因为每一层都有自己的速度、自己的起拍、自己的淡入。
Here's a very real trap I fell into. You generate several layers separately, stack them, and they don't line up — because each layer has its own tempo, its own downbeat, its own fade-in.

所以我给每一条提示词都加一句尾巴，我管它叫"对齐尾巴"：
So I added the same tail to every prompt. I call it the alignment tail:

> 从 0 秒第一拍就进，不要前奏，不要淡入，不要弱起，严格量化到 4/4 网格，机械般精准，122 BPM。
> Start on beat one at 0:00, no intro, no fade-in, no pickup, strictly quantised to a 4/4 grid, machine-precise, 122 BPM.

同一句尾巴，重复一遍又一遍，粘在每一条提示词后面。
The same line, repeated over and over, stuck onto every prompt.

然后那些层就真的能叠在一起了。
Then the layers actually stack.

[停顿 / pause]

这件事情不浪漫。但它是从"AI 给我一堆好东西"到"我能用这些东西做出作品"之间，唯一的一座桥。
It isn't romantic. But it's the only bridge between "AI gave me a pile of nice things" and "I can make work out of this."

---

## 6:30 第二件：三个音，够不够长成一首歌 / Two: three notes — enough for a track?（4 分半 / 4.5 min）

第二件事，我更想讲。
The second one is what I really want to talk about.

我让 GPT 给我一个 Ableton 工程。它给了我一个 .als 文件——不是一段音频，是一个能打开的工程：五条轨，四条 MIDI、一条音频，总线链、混响、延迟、十六个自动化包络，全都架好了。
I asked GPT for an Ableton project. It gave me an .als file — not audio, but a project that opens: five tracks, four MIDI and one audio, the master chain, reverb, delay, sixteen automation envelopes, all set up.

[停顿 / pause]

然后我打开它，发现它做的全部事情，是**三个音**。
Then I opened it and found that everything it did came down to **three notes**.

808 那一条轨，只有三个音高：C、D、升 F。112 速度，反复。
The 808 track has only three pitches: C, D, F-sharp. 112 BPM, on repeat.

[停顿 / pause]

我盯着它看了很久，然后我明白了一件事：
I stared at it for a while, and then I understood something:

**它给我的不是一首歌，是一个动机。**
**It didn't give me a song. It gave me a motif.**

三个音够了。贝多芬第五交响曲开头也就四个音。问题从来不是音符够不够，是这三个音之后，你打算做什么。
Three notes are enough. Beethoven's Fifth opens with four. The question was never whether there are enough notes — it's what you do after those three.

它做的部分到此为止。接下来是我的活儿：
That's where its part ends. The rest is my work:

第一步，让它变成节奏。三个音重复，808 套鼓锁上去，它就从"音"变成了"groove"。
Step one: make it a rhythm. Repeat the three notes, lock the drums to them, and they stop being notes and become a groove.

第二步，让它变成旋律和和声。旋律在 C–E–F–G–E–C♯ 上展开，铺底从 G3 一路堆到 D♯5——骨架还是那几个音，只是摊开了。
Step two: turn it into melody and harmony. The melody unfolds over C–E–F–G–E–C♯, the pad stacks from G3 up to D♯5 — same skeleton, just spread out.

第三步，给它一个理由。为什么这里要进鼓，为什么这里要空四拍，为什么这个音色要脏一点。
Step three: give it a reason. Why the drums come in here, why these four bars stay empty, why this sound should be a little dirty.

[停顿 / pause]

这三步，模型一步都替不了我。不是它做不到，是它不知道我想要什么。
The model can't do any of these three for me. Not because it can't — because it doesn't know what I want.

所以我一直坚持一件事：**音频可以用，但要改，就让它给 MIDI。**
Which is why I insist on one thing: **audio is usable, but if you want to change it, ask for MIDI.**

这个区别很关键。音频是结果，你只能剪、只能加效果，改不了任何一个音。MIDI 是意图，每一个音高都在那儿，你可以量化、移调、换乐器、换速度。
The difference matters. Audio is a result — you can cut it, you can add effects, but you can't change a single note. MIDI is intent — every pitch is there, ready to quantise, transpose, re-voice, re-time.

几个 KB，永远可改。
A few KB, always editable.

[停顿 / pause]

还有个更好玩的。同一套代码，我只要换一个音阶，歌就换了一个国家。
And here's the fun part. With the same code, changing one scale changes the country.

换成中东的 Hijaz 音阶，它变成集市和宣礼塔；换成日本的平调子，五声音阶，它立刻变成京都的雨。
Switch to the Hijaz scale and it becomes a bazaar and a minaret; switch to the Japanese hirajōshi, five notes, and it becomes rain in Kyoto.

一样的骨架，不一样的口音。
Same skeleton, different accent.

这就是我理解的创作：**AI 负责把可能性摊开，人负责选。**
That's how I understand creation: **AI spreads the possibilities out. A person chooses.**

---

## 11:00 第三件：手，就是推子 / Three: your hand is the fader（4 分半 / 4.5 min）

第三件事，是我今晚最想现场给你们玩的。
The third one is what I most want you to play with tonight.

[举起手 / raise your hand]

我的手，现在是一个乐器。
My hand is an instrument.

摄像头对着我，我在空中动，声音和画面跟着我动。手抬起来，混响变大；手捏合，滤波器关上；手快速一划，画面切一个场景。
A camera watches me. I move in the air, and sound and image move with me. Hand up — more reverb. Fingers pinch — the filter closes. A fast swipe — the visuals cut to another scene.

没有控制器，没有鼠标。手既是指挥，也是推子。
No controller, no mouse. The hand is both conductor and fader.

[停顿 / pause]

这里有件事我必须说清楚，因为我不想让你们误会。
One thing I have to be precise about, because I don't want you to misunderstand.

**整条链路里，只有一步是机器学习。**
**Only one step in the whole chain is machine learning.**

摄像头画面交给手部模型，它在本机认出我的手掌和二十一个关键点。这一步是模型，是预训练的，跟我没关系，也不是拿我的动作训练出来的。
The camera frames go to a hand model that runs locally and finds my palm and twenty-one landmarks. That step is a model. It's pre-trained. It has nothing to do with me, and it was not trained on my movements.

剩下的全是规则。我的代码拿到这二十一个点，算出三样东西：
Everything after that is rules. My code takes those twenty-one points and computes three things:

手指弯曲到什么程度，
how far the fingers are bent,

手腕在什么高度，
how high the wrist is,

手移动得多快。
how fast the hand is moving.

然后就是阈值判断。稳稳伸出三根手指——切效果。快速向左挥——换场景。手腕往上抬——改参数。
Then come thresholds. Hold three fingers steady — switch effect. Fast swipe left — change scene. Raise the wrist — change a parameter.

[停顿 / pause]

说白了：**模型负责"看见"手，规则负责"解释"手在说什么。**
Put simply: **the model sees the hand. The rules decide what the hand means.**

中间没有学习，没有神经网络在猜我想要什么，就是我写死的判断。
There's no learning in between, no network guessing what I want — just decisions I wrote down.

我为什么强调这个？因为很多人以为"手一挥画面就变"背后是 AI 懂你。不是的。是我提前想好了，手一挥应该发生什么。
Why do I stress this? Because many people assume that when a hand moves and the image changes, some AI understands them. It doesn't. I decided in advance what a hand movement should do.

创作里最不值钱的是模型，最值钱的是那个"想好了"。
In creative work, the model is the cheapest part. The thinking is what costs.

[现场演示，边玩边说 / live demo, talking while playing]
你们谁上来试一下。别怕，它不会咬人。
Someone come up and try. Don't worry, it doesn't bite.

感受一下这个延迟——手已经动了，画面晚了一点点。这一点点，就是全部的手艺。
Feel the latency — your hand has moved, the image lags a little. That little bit is the whole craft.

---

## 15:30 收尾 / Closing（1 分钟 / 1 min）

三件事讲完了，我想说一个共同点。
Three things, and one thing they share.

提示词写音乐，AI 给了我一批分层素材。
Prompts for music: AI gave me a set of layered material.

三个音，AI 给了我一个动机。
Three notes: AI gave me a motif.

手势控制，AI 只给了我一个"看见手"的能力。
Gesture control: AI gave me only the ability to see a hand.

每一次，AI 给我的都是**一个开头**。都不完整，都需要有人接着干。
Every time, what AI gave me was **a beginning**. Never complete. Always needing someone to carry on.

所以今晚这个问题，我的答案是：
So my answer to tonight's question is:

**AI 不替你创作。它把空白处填满一半，剩下的一半，才是你。**
**AI doesn't create for you. It fills half the blank. The other half is you.**

[停顿 / pause]

现在，谁想上来，用你的手，让这个房间发出声音？
Now — who wants to come up, use your hand, and make this room make a sound?

---

# 备用问答 / Q&A Backup

**问：AI 做的音乐有版权吗？能商用吗？**
**Q: Is AI music copyrighted? Can I use it commercially?**

答：看平台。SUNO 和 Stable Audio 的免费档一般只能非商用，商用要订阅。另外人声和采样也可能撞，正式发布前我都会再过一遍。
A: Depends on the platform. Free tiers of SUNO and Stable Audio are generally non-commercial; commercial use needs a subscription. Vocals and samples can also collide — I always check again before publishing.

**问：这东西能赚钱吗？**
**Q: Can this make money?**

答：作品本身不赚钱，作品集赚钱。互动装置在商业展览、品牌快闪里是真实需求，客单价不低。今晚这段，就是我的第一件作品集。
A: The work itself doesn't pay. The portfolio does. Interactive installations are a real need in commercial exhibitions and brand pop-ups, and they're not cheap. Tonight is the first piece in my portfolio.

**问：为什么不直接让 AI 出一首完整的？**
**Q: Why not just let AI produce a finished track?**

答：因为它会替我做所有决定，而且是平均水平的决定。我要的是选项，不是成品。
A: Because it makes every decision for me, and makes average ones. I want options, not a finished product.

**问：延迟多少？**
**Q: What's the latency?**

答：本机推理，手势到画面大概几十毫秒，能玩，但做不到零延迟。所以现场我会留一条兜底视频。
A: Local inference — roughly tens of milliseconds from hand to image. Playable, but never zero. That's why I keep a backup video on site.

**问：需要多强的电脑？**
**Q: How powerful a computer do I need?**

答：手部识别很轻，普通笔记本就能跑。真正吃性能的是后面的渲染和音色。
A: Hand tracking is light — an ordinary laptop runs it. What eats performance is the rendering and the sound design behind it.
