# English AIGC Tells & Structural Rewriting Playbook (22 Patterns + Boundaries)

> Scope: English academic papers (SCI/SSCI, Turnitin, iThenticate), technical documentation, engineering blogs, and general essays (GPTZero, Copyleaks, Originality.ai).
> Empirical foundation:
> - **Kobak et al. (2024)**, *Delving into ChatGPT usage in academic writing through excess vocabulary* (`arXiv:2406.07016`, 14M PubMed abstracts).
> - **Liang et al. (2024)**, *Mapping the Increasing Use of LLMs in Scientific Papers* (`arXiv:2404.01268`, 950k arXiv/bioRxiv/Nature papers).
> - **Wikipedia WikiProject AI Cleanup**, *Signs of AI writing*, and **El Attar et al. (2026)** (`arXiv:2606.04177`).

---

## Group A: Staging & Rhetorical Posturing (Act on Sight)

### 1. Negative Parallelism ("Not X, but Y" / "It's not just X; it's Y")
- **Tell**: `not only X, but Y`, `it's not merely X—it's Y`, `This does not mean X. It means Y.`, or clipped negative tails (`..., no guessing`).
- **Why it flags**: The negative half invents a strawman nobody claimed just to make the positive half sound profound.
- **Before**: *It's not just a caching layer; it's a fundamental shift in how distributed teams reason about state.*
- **After**: *The caching layer lets distributed services read shared state locally without round-trips to the primary database.*
- **Keep**: Genuine corrections of a real misconception or two informative halves (*"The timeout occurred during TLS handshaking, not during SQL execution."*).

### 2. One-Line Closers & Dramatic Fragments
- **Tell**: Standalone punchline paragraphs repeating the point (*"That is the real win."*, *"Let that sink in."*, *"Read that again."*), moralizing explainers after an example (*"This highlights the importance of..."*), or three verbless fragments in a row (*"No prior. No heuristics. Just scale."*).
- **Before**: *The compiler stripped dead branches automatically. No manual flags. No custom passes. That distinction matters.*
- **After**: *The compiler stripped dead branches automatically without requiring manual flags or custom passes.*
- **Keep**: A short sentence carrying a genuinely new fact or reversal (*"The benchmark showed the opposite. Latency doubled at 64 threads."*).

### 3. Pseudo-Profound Aphorisms
- **Tell**: `At its core`, `The real question is`, `what truly matters is`, `X is the currency/language/architecture of Y`, `X becomes a trap when...`.
- **Before**: *At its core, observability is the language of reliability. What really matters is whether operators trust their alerts.*
- **After**: *Operators ignore noisy alerts, so observability tools help only when alerts correspond to real user-facing failures.*
- **Keep**: Attributed historical quotes or metaphors explicitly analyzed by the author.

### 4. Staged Run-Ups & False Candor
- **Tell**: `Let's dive in`, `Here's what you need to know`, `Without further ado`, `Honestly?`, `Here's the thing:`, or vague placeholders like `The hard part is...` / `This post is about the part that doesn't.`
- **Before**: *Let's dive into how WAL checkpointing works in SQLite. Honestly? The tricky part is reader starvation.*
- **After**: *SQLite WAL checkpointing can stall when long-running read transactions prevent the write-ahead log from resetting.*
- **Keep**: Literal parts (*"the second part of the multipart upload"*) and natural conversational openings inside genuine informal chat.

### 5. Arguing With No One (Phantom Objections)
- **Tell**: `To be clear, I'm not saying...`, `Don't get me wrong...`, `One might be tempted to...`, `A naive approach would be...` when no reader raised that option.
- **Before**: *I'm not arguing that unit tests don't matter. A tempting approach would be to mock the entire database, but integration tests against a real container catch migration bugs.*
- **After**: *Running integration tests against a real database container catches schema migration bugs that mocked unit tests miss.*
- **Keep**: Real architectural trade-offs that engineers or reviewers actively weigh against each other.

---

## Group B: Empirical LLM Excess Vocabulary (Lexical Fingerprints)

Unlike Chinese (where templates dominate over single words), English LLMs exhibit massive statistical word-frequency spikes (`delves` 25x excess, `showcasing` 9x, `underscores` 9x in PubMed post-2023).

### 6. Tier-1 Hard Fingerprints (Replace Every Non-Quoted Sighting)

| High-Excess AI Word | Plain, Exact Replacements |
| :--- | :--- |
| `delve` / `delving into` | examine, analyze, investigate, look at |
| `showcase` / `showcasing` | show, demonstrate, present, illustrate |
| `underscore` / `underscoring` | show, confirm, emphasize, point to |
| `pivotal` | central, decisive, important (or state the exact effect) |
| `intricate` / `intricacies` | complex, detailed, specific mechanics |
| `realm` | field, area, domain (or name the specific field directly) |
| `tapestry` (figurative) | mix, combination, network, collection |
| `meticulous` / `meticulously` | careful, step-by-step, detailed (or describe the exact procedure) |
| `multifaceted` | complex, multi-part, having several causes |
| `nuanced` | subtle, conditional, detailed (or state the distinction) |
| `seamless` / `seamlessly` | automatic, direct, without manual steps |
| `testament` (*stands as a testament*) | evidence of, shows that (or cut the wrapper) |
| `garner` / `garnered` | attract, receive, earn, draw |
| `bolster` / `bolstered` | support, strengthen, improve |
| `interplay` | interaction, relationship, trade-off between |
| `elucidate` | clarify, explain, determine |
| `noteworthy` / `invaluable` / `vibrant` | notable / useful / active (or replace with concrete facts) |

### 7. Tier-2 Density-Sensitive Words (Prune Clusters; Keep Literal Uses)
- **Watch for clusters of**: `foster`, `harness`, `leverage` (verb), `crucial`, `comprehensive`, `poised`, `myriad`, `plethora`, `holistic`, `utilize` (use `use`!), `transformative`, `groundbreaking`, `cutting-edge`, figurative `landscape`, `navigate`, `journey`.
- **Keep**: Literal or domain-standard terms (*"leveraging a mechanical lever"*, *"alpine landscape"*, *"robust statistical estimator"*).

---

## Group C: Formulaic Rhythm & Clause Skeletons

### 8. Forced Triads (Rule of Three)
- **Tell**: Automatic 3-item noun/adjective chains (*"fast, scalable, and secure"*; *"innovation, efficiency, and growth"*) or three parallel mini-examples followed by a moral.
- **Fix**: Check whether all three carry distinct meaning. Cut redundant synonyms to two items, or expand the primary mechanism. **Keep** genuine 3-part facts (*"supports Linux, macOS, and Windows"*).

### 9. Em-Dash Overuse (`—` and ` -- `)
- **Tell**: Multiple em-dashes per paragraph acting as lazy universal connectors instead of choosing commas, parentheses, colons, or periods.
- **Rule**: Maximum **1 em-dash per paragraph** in `academic` and `technical` prose (0 preferred unless clarifying an appositive list); in `general` prose, match the author's sample rate. Never touch dashes inside code, CLI flags, URLs, or math.

### 10. Shallow Trailing `-ing` Clauses
- **Tell**: Bolting `, highlighting...`, `, underscoring...`, `, fostering...`, `, ensuring...`, or `, reflecting...` onto the end of a factual sentence.
- **Before**: *The municipality opened two tram lines in 2022, reducing commuter congestion and reflecting the city's enduring commitment to sustainable mobility.*
- **After**: *The municipality opened two tram lines in 2022, which reduced commuter congestion along the northern corridor.*
- **Keep**: Participial clauses that state a verified physical mechanism or direct result (*"releasing 40 MB of heap memory per worker"*).

### 11. Copula Avoidance (Dodging `is`, `are`, and `has`)
- **Tell**: Replacing simple verbs with `serves as`, `stands as`, `functions as`, `boasts`, `features`, `offers`.
- **Before**: *The repository serves as the central configuration store and boasts over forty production templates.*
- **After**: *The repository is the central configuration store and contains more than forty production templates.*
- **Keep**: True functional distinction (*"An S3 bucket temporarily acts as a dead-letter queue during outages"*).

### 12. Monotonous Sentence Length (Low Burstiness CV)
- **Tell**: Five consecutive 18–22 word sentences with identical `Subject + Verb + Object + Modifier` cadence (`Burstiness CV < 0.30`).
- **Fix**: Vary clause architecture naturally—follow a 28-word causal sentence with an 11-word empirical observation, without degenerating into choppy 4-word fragments.

### 13. Repeated Sentence Openings & Passive Hiding
- **Tell**: Starting 3+ consecutive sentences with `The system... / The model... / Additionally,...`, or hiding known actors behind agentless passives (*"Configuration files are validated automatically"*).
- **Keep**: Standard methodological passives in scientific papers (*"Samples were centrifuged at 3,000 rpm for 10 min"*) where the procedure, not the technician, is the topic.

---

## Group D: Inflation, Authority & Formatting Tells

### 14. Inflated Significance & Stock "Challenges and Future Outlook" Closings
- **Tell**: `marks a pivotal milestone`, `leaves an indelible mark`, `Despite these challenges, X continues to thrive`, `The future looks bright`.
- **Fix**: Delete generic applause and end on the last concrete empirical result or specific unanswered technical question.

### 15. Vague Attributions & Borrowed Authority
- **Tell**: `Experts argue`, `Industry reports suggest`, ` Studies have shown` (without citation), or name-dropping media outlets instead of stating the argument.
- **Fix**: Cite the exact source present in the material, or keep the epistemic limitation explicit without inventing citations.

### 16. Promotional / Brochure Tone
- **Tell**: `nestled in the heart of`, `breathtaking`, `rich heritage`, `diverse array of`, `commitment to excellence`.
- **Fix**: Strip evaluative adjectives and state observable facts.

### 17. Decorative Bold & Colon Bullet Lists
- **Tell**: Every bullet starts with `- **Title Case Label:** Sentence repeating the label`, or random mid-sentence bolding of **acronyms** and **buzzwords**.
- **Fix**: Convert small decorative lists into cohesive prose paragraphs; keep bolding only in genuine reference tables/glossaries.

### 18. Decorative Title-Case Headings, Emojis & Heading Echoes
- **Tell**: `## 🚀 Unlocking The Power Of Distributed Tracing` followed immediately by `Distributed tracing is essential.`
- **Fix**: Remove emojis, follow the document's heading case convention (sentence case by default unless file structure locks existing anchors), and delete first sentences that merely repeat the heading.

---

## Group E: Draft Leftovers, Reader Mismatch & Academic Over-Reduction Traps

### 19. Chatbot Wrappers, Meta-Narration & Cutoff Disclaimers
- **Tell**: `Great question!`, `Certainly! Here is...`, `I hope this helps!`, `As of my last update...`, `While specific details are scarce, she likely...`, or self-referential narration (`This section was updated to replace...`, `The table below summarizes...` when obvious).
- **Fix**: Strip wrappers outright; never guess missing facts; let tables/sections speak directly about the subject.

### 20. Wrong-Reader Context Rebuilding & Academic Register Violations
- **Wrong Reader (Thread/PR Replies)**: Re-explaining background the teammate just wrote and burying the decision in the last paragraph. **Fix**: Lead with the decision in line 1, followed only by the new constraint or evidence.
- **Academic Register Violations (Over-Reduction Trap)**: Never "humanize" an English research paper by adding contractions (`don't`, `it's`, `can't`) or conversational idioms (`at the end of the day`, `pretty much`, `game changer`, `no-brainer`). Academic humanization relies on **precise verbs, concrete scope boundaries, unified terminology, and varied clause lengths**.

### 21. Telegraphic LLM Technical Compression & Elevated Abstract Verbs (Turnitin AI-Paraphrase Trigger)
- **Tell**: When asked to rewrite technical prose without buzzwords, LLMs strip articles (`the`, `a`), prepositions, and causal scaffolding (`so that`, `in order to`), shrinking word count by `15%–30%` (`function_word_ratio < 0.21`) and substituting dense single-word "abstract compression verbs" (`governs`, `yields`, `traverses`, `seeds`, `evicts`, `dampens`, `exhausts`, `resides`, `conveys`, `orchestrates`).
- **Banned Compression Verb Substitutions**:

| Elevated LLM Compression Verb | Plain Engineering / Human Verbs |
| :--- | :--- |
| `governs` | controls, manages, is used for |
| `yields` | gives, produces, returns, generates |
| `traverses` | is sent over, travels across, passes through |
| `seeds` | sets, initializes, starts from |
| `evicts` | removes, drops, clears |
| `dampens` | smooths out, reduces, weakens |
| `exhausts` | uses up, consumes too much |
| `resides` / `executes` | stays / runs on, is stored in |
| `conveys` | carries, contains, sends |

- **Before (Hyper-Compressed LLM Output)**: *Stacks follow demand: mqttTask allocates 8192 bytes. Workloads execute at the lowest viable tier. Calling vTaskDelayUntil() locks wake-ups, keeping 20 Hz timing steady. Overflow-safe math governs local alarms; alerts traverse TLS 8883 and evict older packets.*
- **After (Natural Human Engineering Prose)**: *We sized each task stack to fit what it actually needs: mqttTask is given 8192 bytes for TLS handshakes, whereas sensorTask only needs 4096 bytes. Every job runs on the lowest tier that still meets its timing budget. Because vTaskDelayUntil() anchors each wake-up to an absolute RTOS tick, the 20 Hz loop stays steady even when I2C reads vary slightly, and overflow-safe subtraction prevents timer wrap-around bugs in local alarms.*
- **Keep**: Standard concise phrasing inside compact specification tables and figure captions where space is genuinely constrained.

### 22. 100% Simple-Present Active Voice Monotony & Participial `-ing` Tail Stacking
- **Tell**: Every sentence follows `Noun + simple-present active verb + object, <verb>ing <effect>` (e.g., `...stalls for 3 seconds, missing falls.`, `...locks wake-ups, keeping 20 Hz steady.`, `...reconnects first, buffering packets.`). Human engineering reports naturally mix **present perfect** (`we have developed`, `has been disabled`), **procedural passive** (`is allocated`, `is encrypted with`, `was validated`), and **explicit finite clauses** (`so that`, `which`, `because`, `and thus`).
- **Before**: *A sequential loop stalls for 1 to 3 seconds, missing falls. When Wi-Fi fails, mqttTask reconnects before reading eventQueue, buffering packets. Validation in W3C TD Playground passed all checks.*
- **After**: *If we used a single Arduino super-loop, Wi-Fi or TLS handshakes would block execution for 1 to 3 seconds and could cause the node to miss a fall entirely. When Wi-Fi drops, mqttTask retries the connection before calling xQueueReceive(), so unsent packets stay buffered inside eventQueue. Validation in the W3C TD Playground for JSON, JSON Schema, and JSON-LD was successful.*
- **Keep**: Occasional finite `-ing` clauses only when expressing genuine simultaneous action (*"while averaging normal readings over 5 seconds"*).
