AI-Melee: play Super Smash Bros. Melee on PC against the Phillip AI (built on [melee-pc](https://github.com/999sian/melee-pc), [slippi-ai](https://github.com/vladfi1/slippi-ai) and [phillip](https://github.com/vladfi1/phillip)).

**Windows 10/11 (64-bit):** download `AI-Melee-Windows-x86_64.zip` below, extract it and double-click **AI-Melee.exe**; see [the Windows steps in the README](https://github.com/zurgace/aimelee#install-on-windows-1011), also in `README-AI-Melee.txt` inside the zip. Nothing else to install: Python comes inside the zip, and Phillip is downloaded on the first run. You need your own NTSC-U 1.02 disc image.

**Linux (64-bit, 2024 or newer):** paste one line in a terminal; it installs into your home folder without a password, adds AI-Melee to the app menu and opens it ([README](https://github.com/zurgace/aimelee#install-on-linux)):

    curl -fsSL https://raw.githubusercontent.com/zurgace/aimelee/main/install.sh | sh

**Training Mode** opens [TM-CE](https://github.com/AlexanderHarrison/TrainingMode-CommunityEdition) in Dolphin; install Dolphin or Slippi Launcher and download TM-CE yourself (patch your disc as its release says).

**Controller** shows your GameCube controller (official Wii U / Switch adapter) as Melee reads it, and walks a [PhobGCC](https://phobgcc.com) through calibration with each notch's target. No Dolphin or test disc needed.

No game data is included. The build isn't code-signed, so Windows SmartScreen asks once (More info → Run anyway).
