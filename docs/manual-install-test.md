# Testing an installation by hand

`e2e/smoke/hardware_test` builds a medium that installs the example release onto a spare UEFI laptop, so that a maintainer can try the whole flow of [installation media](installation-media.md) on hardware.
It is for testing only and never for production: its release logs in root on the screen without a password and stays up instead of powering off.
Its medium has no `target_devpaths`, so the installer installs onto the only empty disk and otherwise lists the laptop's disks and asks, on the screen (`console=tty0`) and on a serial console if there is one.
CI only analyzes these targets; it does not build or boot them.

## Building and writing the medium

You need a USB drive of at least 4 GB, whose contents are lost.

```console
cd e2e/smoke
bazel build //hardware_test:hardware_test_installer --output_groups=raw_image
medium=bazel-bin/hardware_test/hardware_test_installer.raw
sha256sum "$medium"
lsblk -d -o NAME,SIZE,TRAN,MODEL  # The USB drive has TRAN usb; /dev/sdX below.
sudo dd if="$medium" of=/dev/sdX bs=4M conv=fsync status=progress
sudo head -c "$(stat -L -c %s "$medium")" /dev/sdX | sha256sum  # Must print the same digest.
```

## Checklist

Use a laptop whose internal disks you may erase, and take photos or a video of the screen throughout.

1. Note the laptop's model and firmware version, and photograph the firmware's list of boot entries.
2. In the firmware setup, often reached with F2, Del or F10 at power-on, disable Secure Boot, enable booting from USB, and disable CSM or legacy boot if present.
3. Plug in the USB drive, power on, open the one-time boot menu, often with F12, F11, F9 or Esc, and choose the UEFI entry of the USB drive.
4. Wait for `rules_mkosi:` lines on the screen.
   - On an empty disk, the installation runs without questions.
   - Otherwise the installer lists the disks and asks for one: photograph the list, type the target's kernel name, such as `nvme0n1`, and press Enter.
     For a disk that is not empty, type `erase nvme0n1` with its name and press Enter; this erases the disk.
5. Wait for `rules_mkosi: installed example-os-hw-test_1 on …` and the power-off, and photograph the last lines before it.
   A line `rules_mkosi: install failed: <CODE>: <reason>` ends the test: photograph it and look the code up in [errors](installation-media.md#errors).
6. Remove the USB drive, then power on.
   The laptop must boot the internal disk without a new boot entry and show a root shell on the screen.
7. Run and photograph:

   ```console
   bootctl status --no-pager | head -n 25
   findmnt -no SOURCE,OPTIONS /
   lsblk -o NAME,SIZE,TRAN,MODEL,PARTLABEL,FSTYPE
   systemctl is-system-running --wait
   systemctl --failed --no-pager
   ```

   `bootctl status` should report Secure Boot disabled, systemd-boot and systemd-stub, `findmnt` a read-only `/dev/mapper/root`, `lsblk` the release's partitions on the target and every other disk as before, and `systemctl is-system-running` `running`.
8. Power off with `systemctl poweroff`.

## Reporting results

Comment on [#272](https://github.com/maxbirkner/rules_mkosi/issues/272) with the laptop's model and firmware version, the rules_mkosi commit, the medium's SHA-256 and whether the read-back matched, which steps passed, and the photos.
For a failure, add the step, the `install failed` line or what the screen showed, and whether it happens again on a second try.
A qualification record follows the [hardware qualification](hardware-qualification.md#installing-from-a-usb-drive) procedure instead.
