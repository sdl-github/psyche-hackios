# Agent instructions

This repository owns shared SM8250 resources and platform operations.
Keep board peripherals, firmware selection, partition layout and power policy
in the device repository. Preserve runtime source filenames, classes, symbols,
bundle IDs and protocol IDs.

Read these UniXNU pages before editing:

1. https://unixnu.com/porting/
2. https://unixnu.com/porting/soc-support
3. https://unixnu.com/reference/components
4. https://unixnu.com/porting/device-tree
5. https://unixnu.com/drivers/device-tree-matching

Do not treat `dts/sm8250.dtsi` as a build input until its placeholders have
been replaced with values from a reviewed SM8250 source.
