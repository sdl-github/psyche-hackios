/*
 * Bring-up link inputs for NativeUfs with an empty root-policy table.
 *
 * Self-contained on purpose: this object is compiled with the kernel target and
 * -nostdinc, so it must not pull host libc headers. verified_root_policy_count
 * is 0, so NativeUfsBlock::configureVerification() returns at its policy-count
 * check before it reads the key or calls vr_open: verification is disabled, not
 * approximated. Publishing a root window needs a signed policy bundle.
 */
typedef unsigned char uint8_t;
typedef unsigned long size_t;
typedef unsigned long long uint64_t;

#define VR_KEY_BYTES 395u
#define VR_SIGNATURE_BYTES 384u
#define VR_FORMAT 1

struct vr_crypto {
	int (*sha256)(const void *, size_t, uint8_t[32]);
	int (*rsa3072_sha256)(const uint8_t[VR_KEY_BYTES], const uint8_t[32],
	    const uint8_t[VR_SIGNATURE_BYTES]);
};

struct vr_view {
	const uint8_t *hashes;
	uint64_t image_bytes, block_count, generation;
	uint8_t volume_uuid[16], image_sha256[32];
};

struct NativeVerifiedBlockPolicy {
	const uint8_t *manifest;
	uint64_t manifestBytes;
};

extern "C" {

extern const uint8_t verified_root_key[VR_KEY_BYTES] = { 0 };

extern const NativeVerifiedBlockPolicy verified_root_policies[1] = { { 0, 0 } };

extern const uint64_t verified_root_policy_count = 0;

extern const struct vr_crypto vr_xnu_crypto = { 0, 0 };

int
vr_open(const uint8_t *, size_t, const uint8_t[VR_KEY_BYTES], uint64_t,
    const struct vr_crypto *, struct vr_view *)
{
	return VR_FORMAT;
}

int
vr_open_header(const uint8_t *, size_t, const uint8_t[VR_KEY_BYTES], uint64_t,
    const struct vr_crypto *, struct vr_view *)
{
	return VR_FORMAT;
}

int
vr_verify_block(const struct vr_view *, uint64_t, const void *, size_t,
    const struct vr_crypto *)
{
	return VR_FORMAT;
}

void
boot_progress_poll(void)
{
}

void
sheng_pmgr_run(void)
{
}

/* NativeRamBlock weak-imports this from payload-addon-release.patch; without it
 * the RAM seed simply keeps the loader's pages. */
bool
ml_static_mfree_prepare(unsigned long, unsigned long)
{
	return false;
}

/* No GPU addon is carried by this payload; the owner path probes this first. */
int
native_ram_block_gpu_addon(const uint8_t **, uint64_t *)
{
	return 0;
}
}
