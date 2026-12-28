//! Masked frame-difference grid counts for ShadowPlayer.
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_grid_refinement

use std::mem::{align_of, size_of, MaybeUninit};
use std::slice;

const MAX_AXIS: u32 = 8192;
const MAX_PIXELS: usize = 16_000_000;
const MAX_GRID_AXIS: u32 = 64;
const INVALID: i32 = -1;

// This checks arithmetic and alignment, not whether memory is actually mapped.
fn address_range<T>(pointer: *const T, length: usize) -> Option<(usize, usize)> {
    if pointer.is_null() || (pointer as usize) % align_of::<T>() != 0 {
        return None;
    }
    let bytes = length.checked_mul(size_of::<T>())?;
    if bytes == 0 || bytes > isize::MAX as usize {
        return None;
    }
    let start = pointer as usize;
    Some((start, start.checked_add(bytes)?))
}

fn overlaps(first: (usize, usize), second: (usize, usize)) -> bool {
    first.0 < second.1 && second.0 < first.1
}

// Dimensions and lengths have already been validated. Each cell uses the
// half-open boundaries floor(i * axis / grid), including non-divisible axes.
fn count_cells(
    delta: &[u8],
    visible: &[u8],
    width: usize,
    height: usize,
    rows: usize,
    cols: usize,
    threshold: u32,
    output: &mut [MaybeUninit<u64>],
) {
    for row in 0..rows {
        let top = row * height / rows;
        let bottom = (row + 1) * height / rows;
        for col in 0..cols {
            let left = col * width / cols;
            let right = (col + 1) * width / cols;
            let mut visible_count = 0_u64;
            let mut changed_count = 0_u64;
            let mut intensity_sum = 0_u64;
            for y in top..bottom {
                let base = y * width;
                for x in left..right {
                    let index = base + x;
                    if visible[index] == 255 {
                        let value = u32::from(delta[index]);
                        visible_count += 1;
                        if value > threshold {
                            changed_count += 1;
                        }
                        intensity_sum += u64::from(value);
                    }
                }
            }
            let offset = (row * cols + col) * 3;
            output[offset].write(visible_count);
            output[offset + 1].write(changed_count);
            output[offset + 2].write(intensity_sum);
        }
    }
}

// OpenAI-Codex_SourceCode04: Count a validated all-visible plane by cell area.
fn count_all_visible_cells(
    delta: &[u8],
    width: usize,
    height: usize,
    rows: usize,
    cols: usize,
    threshold: u32,
    output: &mut [MaybeUninit<u64>],
) {
    for row in 0..rows {
        let top = row * height / rows;
        let bottom = (row + 1) * height / rows;
        for col in 0..cols {
            let left = col * width / cols;
            let right = (col + 1) * width / cols;
            let visible_count = ((bottom - top) * (right - left)) as u64;
            let mut changed_count = 0_u64;
            let mut intensity_sum = 0_u64;
            for y in top..bottom {
                let base = y * width;
                for &value in &delta[base + left..base + right] {
                    if u32::from(value) > threshold {
                        changed_count += 1;
                    }
                    intensity_sum += u64::from(value);
                }
            }
            let offset = (row * cols + col) * 3;
            output[offset].write(visible_count);
            output[offset + 1].write(changed_count);
            output[offset + 2].write(intensity_sum);
        }
    }
}

#[no_mangle]
pub extern "C" fn sp_grid_abi_v1() -> u32 {
    1
}

/// Count visible and changed pixels and sum their differences in each cell.
///
/// Returns 0 on success and a nonzero value on invalid arguments. No output is
/// written on failure. Inputs may overlap each other, but neither may overlap
/// the output. Visibility bytes must be 0 or 255.
///
/// # Safety
///
/// For arguments passing the structural checks, the caller must supply two
/// readable, initialized byte ranges within valid allocations and an aligned,
/// writable range of `out_len` u64 elements within a valid allocation. The
/// output may be uninitialized. The caller must preserve pointer provenance
/// and prevent concurrent mutation of the inputs or access to the output for
/// the duration of the call. Address checks cannot establish memory validity.
#[no_mangle]
pub unsafe extern "C" fn sp_grid_count_v1(
    delta: *const u8,
    delta_len: usize,
    visible: *const u8,
    visible_len: usize,
    width: u32,
    height: u32,
    rows: u32,
    cols: u32,
    threshold: u32,
    out: *mut u64,
    out_len: usize,
) -> i32 {
    if width == 0
        || height == 0
        || width > MAX_AXIS
        || height > MAX_AXIS
        || rows == 0
        || cols == 0
        || rows > height.min(MAX_GRID_AXIS)
        || cols > width.min(MAX_GRID_AXIS)
        || threshold > 254
    {
        return INVALID;
    }

    let (width, height, rows, cols) = (width as usize, height as usize, rows as usize, cols as usize);
    let Some(pixels) = width.checked_mul(height) else {
        return INVALID;
    };
    let Some(elements) = rows.checked_mul(cols).and_then(|cells| cells.checked_mul(3)) else {
        return INVALID;
    };
    if pixels > MAX_PIXELS || delta_len != pixels || visible_len != pixels || out_len != elements {
        return INVALID;
    }

    let (Some(delta_range), Some(visible_range), Some(out_range)) = (
        address_range(delta, delta_len),
        address_range(visible, visible_len),
        address_range(out as *const u64, out_len),
    ) else {
        return INVALID;
    };
    if overlaps(delta_range, out_range) || overlaps(visible_range, out_range) {
        return INVALID;
    }

    // SAFETY: The caller supplies initialized input allocations; lengths and
    // address arithmetic were checked above. Shared inputs may overlap.
    let delta = unsafe { slice::from_raw_parts(delta, delta_len) };
    let visible = unsafe { slice::from_raw_parts(visible, visible_len) };
    let first_non_visible = visible.iter().position(|&value| value != 255);
    if let Some(first) = first_non_visible {
        if visible[first..].iter().any(|&value| value != 0 && value != 255) {
            return INVALID;
        }
    }

    // SAFETY: The caller supplies an exclusive, aligned writable output range,
    // disjoint from both inputs. MaybeUninit has the same layout as u64 and
    // permits uninitialized storage. count_cells writes every element once.
    let output = unsafe { slice::from_raw_parts_mut(out.cast::<MaybeUninit<u64>>(), out_len) };
    if first_non_visible.is_none() {
        count_all_visible_cells(delta, width, height, rows, cols, threshold, output);
    } else {
        count_cells(delta, visible, width, height, rows, cols, threshold, output);
    }
    0
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ptr;

    fn counts(
        delta: &[u8],
        visible: &[u8],
        width: u32,
        height: u32,
        rows: u32,
        cols: u32,
        threshold: u32,
    ) -> Vec<u64> {
        let mut output = vec![u64::MAX; (rows * cols * 3) as usize];
        let status = unsafe {
            sp_grid_count_v1(
                delta.as_ptr(), delta.len(), visible.as_ptr(), visible.len(),
                width, height, rows, cols, threshold, output.as_mut_ptr(), output.len(),
            )
        };
        assert_eq!(status, 0);
        output
    }

    #[test]
    fn abi_and_threshold_mask_boundaries() {
        assert_eq!(sp_grid_abi_v1(), 1);
        let delta = [0, 1, 2, 255, 9, 10, 11, 12, 254, 255, 0, 1];
        let visible = [255, 255, 0, 255, 0, 255, 255, 255, 255, 0, 255, 255];
        assert_eq!(
            counts(&delta, &visible, 4, 3, 2, 2, 10),
            [2, 0, 1, 1, 1, 255, 2, 1, 264, 4, 2, 24],
        );
        assert_eq!(counts(&[254, 255], &[255, 255], 2, 1, 1, 1, 254), [2, 1, 509]);
    }

    #[test]
    fn non_divisible_cells_and_empty_cells() {
        let delta: Vec<u8> = (1..=15).collect();
        assert_eq!(
            counts(&delta, &[255; 15], 5, 3, 2, 3, 0),
            [1, 1, 1, 2, 2, 5, 2, 2, 9, 2, 2, 17, 4, 4, 40, 4, 4, 48],
        );
        assert_eq!(counts(&delta, &[0; 15], 5, 3, 2, 3, 0), [0; 18]);
        assert_eq!(counts(&[0, 0], &[255, 0], 2, 1, 1, 2, 0), [1, 0, 0, 0, 0, 0]);
        // The two read-only inputs may be the same allocation.
        assert_eq!(counts(&[0, 255], &[0, 255], 2, 1, 1, 1, 0), [1, 1, 255]);
        let shared = [0, 255];
        assert_eq!(counts(&shared, &shared, 2, 1, 1, 1, 0), [1, 1, 255]);
    }

    #[test]
    fn initializes_uninitialized_output() {
        let delta = [4_u8, 9];
        let visible = [255_u8, 255];
        let mut output = [std::mem::MaybeUninit::<u64>::uninit(); 3];
        let status = unsafe {
            sp_grid_count_v1(
                delta.as_ptr(), 2, visible.as_ptr(), 2, 2, 1, 1, 1, 4,
                output.as_mut_ptr().cast::<u64>(), 3,
            )
        };
        assert_eq!(status, 0);
        // SAFETY: A successful call initializes every output element.
        let result = unsafe { [output[0].assume_init(), output[1].assume_init(), output[2].assume_init()] };
        assert_eq!(result, [2, 1, 13]);
    }

    #[test]
    fn overwrites_every_cell_including_empty_cells() {
        let delta: Vec<u8> = (1..=15).collect();
        for visible in [
            [0_u8; 15],
            [255_u8; 15],
            [255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255],
        ] {
            let mut output = [u64::MAX; 18];
            let status = unsafe {
                sp_grid_count_v1(
                    delta.as_ptr(), 15, visible.as_ptr(), 15, 5, 3, 2, 3, 7,
                    output.as_mut_ptr(), output.len(),
                )
            };
            assert_eq!(status, 0);
            assert_eq!(output.as_slice(), reference(&delta, &visible, 5, 3, 2, 3, 7).as_slice());
        }
    }

    #[test]
    fn invalid_arguments_leave_output_unchanged() {
        let delta = [1_u8; 4];
        let visible = [255_u8; 4];
        let mut output = [91_u64; 6];
        let cases = [
            (0, 2, 1, 1, 0, 4, 4, 3),
            (2, 0, 1, 1, 0, 4, 4, 3),
            (8193, 1, 1, 1, 0, 4, 4, 3),
            (8192, 8192, 1, 1, 0, 4, 4, 3),
            (2, 2, 0, 1, 0, 4, 4, 3),
            (2, 2, 1, 3, 0, 4, 4, 3),
            (2, 2, 65, 1, 0, 4, 4, 3),
            (2, 2, 1, 1, 255, 4, 4, 3),
            (2, 2, 1, 1, 0, 3, 4, 3),
            (2, 2, 1, 1, 0, 4, usize::MAX, 3),
            (2, 2, 1, 1, 0, 4, 4, 2),
            (2, 2, 1, 1, 0, 4, 4, usize::MAX),
        ];
        for (width, height, rows, cols, threshold, dl, vl, ol) in cases {
            let status = unsafe {
                sp_grid_count_v1(
                    delta.as_ptr(), dl, visible.as_ptr(), vl, width, height, rows, cols,
                    threshold, output.as_mut_ptr(), ol,
                )
            };
            assert_ne!(status, 0);
            assert_eq!(output, [91; 6]);
        }
        // OpenAI-Codex_SourceCode04: Reject invalid bytes before any output writes.
        for invalid_visible in [[1, 255, 255, 255], [255, 255, 255, 1], [255, 0, 255, 1]] {
            let status = unsafe {
                sp_grid_count_v1(
                    delta.as_ptr(), 4, invalid_visible.as_ptr(), 4, 2, 2, 1, 1, 0,
                    output.as_mut_ptr(), 3,
                )
            };
            assert_ne!(status, 0);
            assert_eq!(output, [91; 6]);
        }
        for (dp, vp, op) in [
            (ptr::null(), visible.as_ptr(), output.as_mut_ptr()),
            (delta.as_ptr(), ptr::null(), output.as_mut_ptr()),
            (delta.as_ptr(), visible.as_ptr(), ptr::null_mut()),
        ] {
            let status = unsafe { sp_grid_count_v1(dp, 4, vp, 4, 2, 2, 1, 1, 0, op, 3) };
            assert_ne!(status, 0);
            assert_eq!(output, [91; 6]);
        }
    }

    #[test]
    fn reject_overlapping_output_and_misalignment() {
        let delta = [7_u8; 4];
        let visible = [255_u8; 4];
        let mut output = [u64::MAX; 3];
        let out = output.as_mut_ptr();
        let overlapping = unsafe { out.cast::<u8>().add(1) } as *const u8;
        let first = unsafe {
            sp_grid_count_v1(overlapping, 4, visible.as_ptr(), 4, 2, 2, 1, 1, 0, out, 3)
        };
        let second = unsafe {
            sp_grid_count_v1(delta.as_ptr(), 4, overlapping, 4, 2, 2, 1, 1, 0, out, 3)
        };
        assert_ne!(first, 0);
        assert_ne!(second, 0);
        assert_eq!(output, [u64::MAX; 3]);

        #[repr(align(8))]
        struct Aligned([u8; 32]);
        let mut storage = Aligned([42; 32]);
        let misaligned = unsafe { storage.0.as_mut_ptr().add(1).cast::<u64>() };
        let status = unsafe {
            sp_grid_count_v1(delta.as_ptr(), 4, visible.as_ptr(), 4, 2, 2, 1, 1, 0, misaligned, 3)
        };
        assert_ne!(status, 0);
        assert_eq!(storage.0, [42; 32]);
        assert!(address_range(usize::MAX as *const u8, 2).is_none());
        assert!(address_range(delta.as_ptr(), usize::MAX).is_none());
    }

    // Independent pixel-to-cell reference, rather than the cell traversal above.
    fn reference(
        delta: &[u8], visible: &[u8], width: usize, height: usize,
        rows: usize, cols: usize, threshold: u32,
    ) -> Vec<u64> {
        let mut result = vec![0_u64; rows * cols * 3];
        for y in 0..height {
            let mut row = 0;
            while row + 1 < rows && y >= (row + 1) * height / rows {
                row += 1;
            }
            for x in 0..width {
                let mut col = 0;
                while col + 1 < cols && x >= (col + 1) * width / cols {
                    col += 1;
                }
                let index = y * width + x;
                if visible[index] != 255 {
                    continue;
                }
                let offset = (row * cols + col) * 3;
                let value = u32::from(delta[index]);
                result[offset] += 1;
                if value > threshold {
                    result[offset + 1] += 1;
                }
                result[offset + 2] += u64::from(value);
            }
        }
        result
    }

    #[test]
    fn deterministic_grids_match_pixel_reference() {
        let mut state = 0x732a_91c5_u32;
        for height in 1..=7_usize {
            for width in 1..=9_usize {
                let mut delta = Vec::new();
                let mut visible = Vec::new();
                for _ in 0..width * height {
                    state = state.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
                    delta.push((state >> 24) as u8);
                    state = state.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
                    visible.push(if state & 0x8000_0000 == 0 { 0 } else { 255 });
                }
                for rows in 1..=height.min(4) {
                    for cols in 1..=width.min(4) {
                        for threshold in [0, 127, 254] {
                            assert_eq!(
                                counts(&delta, &visible, width as u32, height as u32,
                                       rows as u32, cols as u32, threshold),
                                reference(&delta, &visible, width, height, rows, cols, threshold),
                            );
                        }
                    }
                }
            }
        }
    }

    // OpenAI-Codex_SourceCode04: Compare full visibility with the pixel reference.
    #[test]
    fn full_visibility_matches_reference_for_uneven_and_narrow_cells() {
        for (width, height, rows, cols) in [
            (13_usize, 7_usize, 3_usize, 4_usize),
            (1, 19, 19, 1),
            (19, 1, 1, 7),
            (9, 8, 8, 9),
        ] {
            let delta: Vec<u8> = (0..width * height)
                .map(|index| ((index * 73 + 19) % 256) as u8)
                .collect();
            let visible = vec![255_u8; width * height];
            for threshold in [0, 254] {
                assert_eq!(
                    counts(
                        &delta, &visible, width as u32, height as u32,
                        rows as u32, cols as u32, threshold,
                    ),
                    reference(&delta, &visible, width, height, rows, cols, threshold),
                );
            }
        }
    }

    #[test]
    fn visibility_modes_match_reference_at_threshold_edges() {
        let delta = [0, 1, 254, 255, 0, 255, 254, 1, 0, 255, 1, 254, 0, 1, 255];
        for visible in [
            [255_u8; 15],
            [0_u8; 15],
            [255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255, 0, 255],
        ] {
            for threshold in [0, 254] {
                assert_eq!(
                    counts(&delta, &visible, 5, 3, 2, 3, threshold),
                    reference(&delta, &visible, 5, 3, 2, 3, threshold),
                );
            }
        }
    }

    #[test]
    fn maximum_axis_and_intensity_sum() {
        let delta = vec![255; MAX_AXIS as usize];
        let visible = vec![255; MAX_AXIS as usize];
        let result = counts(&delta, &visible, MAX_AXIS, 1, 1, 64, 254);
        assert_eq!(result.len(), 64 * 3);
        for cell in result.chunks_exact(3) {
            assert_eq!(cell, &[128, 128, 128 * 255]);
        }
    }
}
