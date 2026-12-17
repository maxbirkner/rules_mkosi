# UKI profiles configuration fixture

This configuration tree finalizes the [`two-stage-base-config`](../two-stage-base-config) base into a release with a dm-verity protected root and a UKI with one consumer profile.
mkosi adds the profile from `mkosi.uki-profiles/` after the UKI's default profile, `main`, and gives it the base command line, with the root hash, followed by the profile's `Cmdline=`.
The partitions are those of the [erofs release fixture](../erofs-release-config/mkosi.repart): a compressed root with dm-verity in one A/B slot, which `sysupdate_payload` publishes.
