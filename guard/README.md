# Display-witnessed actions (paper 1 prototype)

The agent decides from signed tiles and must be approved by a second FPGA before
its click lands. Neither the evidence nor the live reference passes through the
agent.

```
guard/page.py       target page; swaps the button when swap.flag appears
guard/agent.py      agent: look through the witness, ask, click (xdotool)
guard/trial.sh      one trial; attack arm swaps after the agent's look
guard/witness.py    PYNQ A: signs the live HDMI, publishes per frame (UDP 9400)
guard/guardian.py   PYNQ B: refuses if crop != witness or live != witness
guard/signature.py  tile grid + gradient signatures (shared, unit-tested)
```

Run order: guardian on pynq2, witness on pynq1, then `./trial.sh control|attack`.

Verdicts are `GO` / `NO-GO` with the reason and the changed cells. Measured
2026-12-17: control 5/5 GO, attack 5/5 NO-GO, refusal in one frame.
