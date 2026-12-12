---
name: sglang-omni-cookbook
description: Refactor or review SGLang-Omni model Cookbooks under docs/cookbook. Use for shortening the path to a first result, reusing shared API examples, relocating advanced material, and checking that documentation changes preserve serving behavior and published links.
metadata:
  version: "0.2"
---

# SGLang-Omni Cookbook

Start with the [repository documentation workflow](../../../docs/README.md). For a PR, pin the head and its merge base. Read the model page, the relevant shared guide, and any existing refactor for that page in [the Cookbook tracker](https://github.com/sgl-project/sglang-omni/issues/3926). Open [the reference cases](references/cases.md) for the closest task or a comparable editorial decision.

**Prose-only edits.** When a task asks to simplify wording, edit explanatory prose only. Keep every existing command, code example, and configuration snippet verbatim, in its original section and order. This includes inline commands and flags. Preserve the instructions that say where, when, and under which conditions to run each step. Keep repeated examples in place, even when a shared guide contains an equivalent example. If a command appears incorrect or outdated, flag it separately for review.

## Before you start

1. Claim the page with a comment on [the Cookbook tracker](https://github.com/sgl-project/sglang-omni/issues/3926) that names the page, the branch, and the shared guide it will reuse. Check first that no open PR already refactors it.
2. List the open PRs that touch the same file: `gh pr list --state open --search "<path>"` and `git log origin/main.. -- <path>` on their branches. Keep the paragraph or heading each one edits byte-identical so both changes merge, and confirm with `git merge-tree --write-tree origin/main <their-head>` after your edit. Name those PRs in your PR description.
3. List the pages that link into this one, with and without fragments: `git grep -n "<page-stem>\.\(md\|html\)" -- docs`. Every fragment in that list must still resolve when you are done, through a kept heading or a `<span id>`.
4. Read every default and limit you will keep from its source, not from the old page: the stage or factory config dataclass for `--<stage>.factory.*` options, the request builder for which fields are rejected, and the transcription or speech adapter for the response shape. Note the file for each number so the PR description can cite it.

## Edit the path to a first result

1. Find the installed backend, checkpoint, launch configuration, readiness signal, and smallest supported request. Match the command and request to the checked-in configuration, package extras, CLI, and request implementation at the target revision. Make the advertised result observable, such as a WAV file or a transcript. If a shared example works with substitutions, link to its exact section and name those substitutions, for example "replace the `model` value `Qwen/Qwen3-ASR-1.7B` with `nvidia/nemotron-3.5-asr-streaming-0.6b`".
2. Move repeated protocol, client, and shared option explanations to the guide that already owns them. Use [TTS](../../../docs/basic_usage/tts.md), [ASR](../../../docs/basic_usage/asr.md), [Omni](../../../docs/basic_usage/omni.md), or [Full-Duplex](../../../docs/developer_reference/full_duplex_guide.md) according to the actual route and backend. Before removing a duplicate, check that the linked example supports the same fields and result. Retain unique facts from both copies.
3. Keep readers' model choices, required inputs, model-specific defaults, supported modes, platform differences, and limits with the model. Use an attributed architecture figure with meaningful alt text after the introduction when it helps explain a choice or data flow. Put long tuning, platform, or benchmark material behind specific links when it interrupts the first-use path. Keep short pages self-contained where that is easier to navigate.
4. Link advanced subpages from the model page's **Advanced Guides** section or from the relevant short summaries. Keep the model page as the sole left-sidebar entry for that Cookbook. Follow the Qwen3-TTS pattern by putting `orphan: true` in each advanced subpage's frontmatter, keeping it outside the Sphinx toctrees, and recording the path and reason in `TOCTREE_EXEMPTIONS` in `scripts/check_doc_style.py`.
5. Use the shared page shape unless the page has a reason not to: introduction with the shared-guide link and the page's scope, **Prerequisites**, **Server Configuration** with the launch command and the readiness check, the first request, model-specific sections, a parameter table that lists only model-specific rows and links the shared fields by name, and **Known Limitations**. Write the readiness check as `curl -fS http://localhost:8000/health` with "wait until it returns HTTP 200"; `-f` fails until the server is ready, which `curl -i` does not.
6. Keep sentences under about thirty words and one idea each. Split a sentence that carries two conditions. Do not add a claim you have not read in code or seen in a recorded run, such as how long a download takes or what a first request costs.

## Verify the diff

- Run the checker from the repository root with the merge base, the head, the page, and any subpage that received moved material:

  ```bash
  python .claude/skills/sglang-omni-cookbook/scripts/check_cookbook_refactor.py \
    origin/main WORKTREE docs/cookbook/<page>.md [docs/cookbook/<page>/<subpage>.md ...]
  ```

  It fails on a changed fenced block, a changed table row, a lost anchor that another page or the page itself still links to, a duplicate anchor, and a relative link whose file or fragment does not resolve. It warns on removed blocks, removed rows, split blocks, and lost anchors nobody links to; confirm each warning in the PR description, for example "the `file`, `model` and `stream` rows moved to ASR Model Usage". Use `HEAD` instead of `WORKTREE` to check a commit, and `--repo` to point at another checkout.
- Compare launch and request commands before and after. For unchanged behavior, preserve configuration flags, working-directory assumptions, checkpoint or served model IDs, ports, shell continuations, and request fields. For a wheel-based path, verify the extra and required files against the published wheel. Point readers to the matching checkout or config download when a later command needs a repository-only file.
- Run `pre-commit run --all-files` and build the Sphinx HTML with `make -C docs html`. Compare warnings against the merge base and inspect the rendered paths through the changed sections. Verify incoming and outgoing links, old anchors, and the owning toctree. Follow the advanced links from the rendered model page and verify that the sidebar lists only the model page for that Cookbook, including when viewing an advanced subpage. Check that each preserved ID occurs once in the rendered page. Delete `docs/_build` afterwards; a stale build breaks `scripts/check_doc_style.py`.
- Re-run the overlapping-PR merge check from **Before you start** against your final head.
- For a changed installation or serving path, use an available authorized backend to check readiness and complete the first request. Record the revision, backend, checkpoint, configuration, and result. Record any path checked only through source or rendering, and never describe a request you did not send as if it ran.
- When the Docs Preview comment appears on the PR, open the side-by-side diff it links for the page and read the changed blocks once more in rendered form. Add that link to the PR description so reviewers start there.

## Report

For a refactor, write the PR description from [the template](references/pr_template.md): what moved and where it now lives, what model behavior the page still explains, the source file behind each kept default, the overlapping PRs and how they still merge, and which checks ran with their result. Separate what was verified from source and rendering from what ran on hardware. Link the PR from the tracker comment that claimed the page.

For a PR review, report findings with a file and line, the reader impact, and a concrete fix. Run the checker on the PR head and quote its failures before reading prose. Separate confirmed failures from unverified runtime claims.
