# Wamith contributor guide

Run bash scripts/public.sh for the public suite. Use the isolated kit described in README.md for full verification. Include test coverage, compatibility impact and rollback instructions in each pull request.

## Branches and review

- Use main for approved stable versions only, via a pull request from develop. Integrate development on develop. Never put development directly on either branch. Start each independent change from the latest develop. Use feature/, fix/, refactor/, docs/ or chore/ followed by a short lowercase Latin slug with hyphens. Push each branch under its own name. Target develop and keep unrelated changes separate.
- Review the actual integration diff, tests, engine and data compatibility, privacy and rollback before merging. Rebuild and retest the prospective merge if the base changes. Honor required reviews and branch protection. An urgent repair goes through a fix branch into develop first. Promote a patch only when the whole develop candidate is ready. Synchronize main back to develop through a reviewed synchronization pull request when necessary.
- Run public build and test checks with read-only permissions. Enforce head and base policy. Never expose secrets or private resources to public jobs or external contributions. Run all protected fixtures, OCR weights and integration checks in private isolation. Record public and private results separately. Keep private evidence local. Review paths, file content, all reachable new commits, binaries and licenses before pushing. Never rewrite published history or delete unmerged work. Verify actual remote state after every write. Never change privacy or bypass security policies.
- Preserve existing functions and compatibility contracts. Obtain explicit owner approval for any exclusion, stage transition, production deployment or stable release. Authorization for a development pull request is limited to the named project and scope.

## Future stable versions

1. Use the agreed semantic vX.Y.Z number and check for existing tags and releases. Never derive the version from a design or phase label. Prepare version metadata, CHANGELOG and release notes on a separate branch and merge into develop through review.
2. Test a clean installation of the final candidate. Obtain owner approval bound to that exact develop commit and version. Open develop into main. Stop if the approved head moves or untested changes appear.
3. Use a merge preserving both histories. Verify that the merge tree matches the approved tree, then test that exact main merge commit. Create an annotated tag on that verified merge SHA. Push only that tag. Never tag a moving branch tip.
4. Publish a non-draft, non-prerelease GitHub Release for the existing tag. With the CLI use `gh release create --verify-tag`. Include features, fixes, incompatible changes, upgrade and rollback requirements, pull request links, and approved assets with checksums when supplied.
5. Check the remote tag's peeled commit against the verified main merge SHA, and verify the published release number and URL. After interruption, resume from a verified existing tag without duplicating a release. Report conflicting targets and never retarget published tags. Record the main pull request, tag, release, SHA and verification results privately.
