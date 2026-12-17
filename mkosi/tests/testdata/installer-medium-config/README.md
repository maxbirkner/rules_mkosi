# Installation medium configuration fixture

This tree extends the [UKI profiles fixture](../uki-profiles-config) into a release that `installer_medium` accepts.

- `mkosi.uki-profiles/20-install.conf` adds an "Install" profile with the ID `rules-mkosi-install`, which a medium boots by default.
  Its command line only adds `rules_mkosi.test_profile=install`, so the boot test can tell the profile from `/proc/cmdline`.
  The UKI has three profiles, `main`, `rules-mkosi-consumer` and `rules-mkosi-install`, so selecting the profile by its ID rather than by its index is observable.
- `mkosi.conf.d/10-boot-counting.conf` names the UKI `rules-mkosi-installer_1+3.efi` with a boot counter, which the medium's ESP drops and its pristine ESP keeps.
