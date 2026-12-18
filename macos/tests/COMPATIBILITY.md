# Protium compatibility testing priorities

These estimated milestones assume a dedicated test Mac, an isolated Steam account and access to the selected titles. Until those are available, use simulated runs to test the framework and mark real game results as untested.

1. **Define a repeatable game test.** QA and product agree on what counts as a successful install, launch, gameplay session, exit and relaunch. Record the game and build, Protium version, Mac and OS, settings, actions, expected result and observation at each stage. **Week 1** delivers one shared checklist and a result format that distinguishes failed, blocked and untested stages.
2. **Automate the repeatable steps.** Test engineering runs the same sequence twice from a known starting state, records the first failing stage and compares the two reports. Keep a tester checkpoint for playable controls and correct rendering. **Week 2** delivers two comparable reports and a simulated failure that the runner detects at the correct stage.
3. **Classify failures from evidence.** Test and runtime engineers use confirmed examples to distinguish Steam, Wine, FEX, graphics, missing dependencies and external launchers. Show the supporting observation and return “unknown” when the cause is unclear. **Week 3** delivers a first classifier tested against labeled cases, with incorrect and unknown results counted separately.
4. **Choose runtime settings automatically.** Runtime engineering detects a game requirement, applies a matching configuration and preserves explicit user choices. **Week 4** delivers one reversible rule checked against the default configuration on a matching title and an unaffected control.
5. **Fix a shared compatibility problem.** Runtime engineering prioritizes a failure reproduced across titles, isolates the responsible component and adds a regression test. **Week 5** delivers a candidate fix with before-and-after results for two affected titles and one unaffected control, or records what evidence is still missing.
6. **Bring testing and recovery into Protium.** App engineering and design show the failed stage, likely cause and selected settings in the interface. Let users review diagnostics, restore previous settings and retry. **Week 6** delivers an in-app walkthrough from a simulated failure through recovery and a successful rerun.

## Run the first implementation

From the repository root with an existing Python 3, use a fresh temporary directory.

```sh
trial=$(mktemp -d)
python3 -IB macos/tests/compatibility_walkthrough.py > "$trial/runs.json"
python3 -IB macos/steamplay compatibility "$trial/runs.json"
python3 -IB macos/steamplay compatibility macos/tests/compatibility-sample.json --summary
python3 -IB -m unittest discover -s macos/tests -p test_compatibility.py
```

The walkthrough repeats one synthetic scenario twice using disposable files.
Expect two passes and one matching repeat. The separate sample contains two
simulated graphics failures and one simulated successful build comparison.
These demonstrate reporting only. They provide no compatibility evidence.

In a build containing this change, choose **Protium → Review Compatibility
Test…** and select either JSON file. The dialog summarizes up to four runs
with diagnostic suggestions. Use the CLI without --summary for full results.

## Record and compare

Copy the sample array format. Use stable game IDs, exact game and Protium
builds, Mac chip, OS build, a repeatable scene or scenario ID and a settings
profile identifier. Use default only when there are no overrides. Identify
simulations as synthetic. Reserve observed for actual checks by an entitled
tester on an isolated test system. The tool trusts that declaration.

Begin each repeat with the same starting snapshot. Verify the installed
build, reach an interactive menu, test input and rendering in the specified
scene, quit normally, then relaunch and revisit the scene. Use pass, fail
or blocked and a short redacted observation at each step. A gameplay pass
requires tester_confirmed set to true. Stop on failure or an unmet
prerequisite. Omitted stages stay untested. Never enter raw logs or secrets.
The full JSON includes the observations. Keep results local.

Compare outcomes across builds only when other conditions match. A shared
candidate groups failures by source, build, Mac, OS, settings, stage and
likely area. Confirm a common cause independently before changing a runtime.
The classifier recognizes a limited set of phrases. Unknown or ambiguous
evidence warrants investigation. The OpenGL preview is a proposed trial
for explicit version requirements on default settings. No setting is saved.
No automatic live game control, repairs or gameplay verification are included.
