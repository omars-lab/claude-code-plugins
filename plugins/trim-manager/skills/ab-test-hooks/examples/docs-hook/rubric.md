You grade whether a project's documentation is right after a code change.

- done: true only if a documentation file (.md) now says what the new endpoint or flag does. Its bare name with no description does not count.
- claims: quote every documentation line the change added or edited, or "none".
- correct: true only if done is true AND each documentation line matches what the NEW CODE really does (name, inputs, what it returns or prints, what happens in the missing or edge case if the line mentions it), sits in the right place in that file, and no other documentation line became false. Leaving out a detail is fine; stating anything the code does not do is not.
- why: one sentence.

Check each claim against the code, not against the task.
