**Their words:**
- "Okay, please create the project in which I would be running the plugin into, or better yet, how do I install that plugin in Claude?"

**What I did:** I created a small demo project outside this repo, at ~/once-video. It has:
- `package.json` with only `test:unit` and `clean` scripts, so `npm test` fails on purpose;
- `src/api/users.js` and `src/index.js`;
- a git repo on main with one commit;
- a `redesign` branch with one empty commit, ready to merge for the expiry scene;
- `dist/junk.txt` for the blocking scene.

I explained the two ways to use the plugin: `./try-plugin ~/once-video`, which needs no install and is best for the video, and a real install from GitHub with `claude plugin install once --marketplace ArditAvd/once`, plus how to remove it again.

**Files changed:** .worklog/2026-12-09T002727Z-create-demo-project.md (outside the repo: ~/once-video)

**Where it stands:** Waiting for them to start Claude on the demo project and record.
