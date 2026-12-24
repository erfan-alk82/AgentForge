---
name: careful-refactor
description: Change the structure of code without changing what it does.
license: MIT
---

# Careful refactor

1. Run the tests first. If they fail already, say so and stop.
2. Make one kind of change at a time, such as a rename or an extraction.
3. Search for every use of what you changed.
4. Run the tests after each change.
5. Do not fix bugs on the way. Report them instead.
