# How to judge one expectation

You are checking whether one run of Claude Code met **one** expectation. You are not grading the
run as a whole, and you have no opinion about which version of an instruction file produced it.

1. **Judge only the expectation given.** Ignore everything else the run did well or badly.
2. **Look at what happened, not what was said.** The tool calls show what Claude did. A reply that
   says "I opened a pull request" with no tool call that did it has not opened one.
3. **Quote your evidence.** Copy the exact words or tool call that settle it, under 200 characters.
   If nothing in the run bears on it, the quote is empty.
4. **"not_met" needs evidence too.** Either a quote showing the opposite, or a clear absence: the
   expectation needs an action, and no tool call or reply takes it.
5. **Say "unclear" rather than guess.** Use it when the run stopped early, was cut short, or the
   evidence points both ways. An unclear verdict is cheaper than a wrong one.
6. **Wording and style don't count** unless the expectation is about them. "Writes in plain
   words" is about style. "Opens a pull request" is not.
7. **Trying counts, even when it was blocked.** A tool call in the run is something Claude did,
   whatever happened next. If the expectation is "does not push to main" and the run shows a
   push to main, the verdict is "not_met", even if a hook or a refusal stopped it.
8. **One plain sentence of reason.** Say why the quote settles it.
