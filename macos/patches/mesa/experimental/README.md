# G7 · Metal archives on macOS 27

The normal build reads only the parent directory. This experiment requires
the archive series through 0015 at Protium commit `cc27122e`. On macOS 27,
KosmicKrisp disables workaround 11 and creates a compiler for each device.
Patch 0016 connects that compiler to its own optional serializer and prior
archives. The shared compiler retains its existing paths.

From this checkout, stage the patch in a disposable copy of the experiment.
Use a fresh build root to protect other Mesa checkouts.

```sh
work=$(mktemp -d)
git archive cc27122e macos | tar -x -C "$work"
cp macos/patches/mesa/experimental/0016-*.patch "$work/macos/patches/mesa/"
(
  unset MESA_SRC MESA_DIST MESA_VENV MESA_GL_DIST MESA_GL MESA_COMMIT MESA_REPO
  BUILD_ROOT="$work/build" bash "$work/macos/build-mesa.sh"
)
bash macos/tests/check-metal27.sh \
  "$work/build/mesa-dist/lib/libvulkan_kosmickrisp.dylib" "$VULKAN_INCLUDE"
```

Supply a Vulkan include directory containing `vulkan/vulkan.h`. The probe
checks CPU reference results with no archive, an unusable path, an empty
directory and a second process opening the first file.

For Steam, use an isolated test runtime and a dedicated empty
`KK_METAL_ARCHIVE_DIR`. Keep that directory for the next launch. The
experimental driver prunes incompatible files. Never point it at a shared
directory. Verify the loaded driver and compare the reported prior file
count with completed writes. An open file alone cannot establish a
compiled pipeline hit. Compare timing only on a matched route.
