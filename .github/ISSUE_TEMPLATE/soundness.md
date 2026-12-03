---
name: Soundness bug
about: A program the checkers accept that still breaks a law's claim
labels: soundness
---

**Law broken:** (1, 2, 3 or 4, and the claim, in one sentence)

**Smallest program:**
```
(the source, minimised)
```

**redteam.py request:**
```json
{"tool": "attack", "lang": "hal", "word": "...", "source": "...", "inputs": [[...]]}
```

**redteam.py response (the finding, trimmed):**
```json
```

**Why the checker missed it:** (two or three sentences)

**Reproduced:** in a freshly booted VM, image from commit `...`
