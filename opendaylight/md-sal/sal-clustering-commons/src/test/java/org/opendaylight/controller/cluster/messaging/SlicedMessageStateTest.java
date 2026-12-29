/*
 * Copyright (c) 2026 Niraj Bajpai and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.controller.cluster.messaging;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;

import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.Objects;
import org.junit.Test;
import org.opendaylight.raft.spi.FileBackedOutputStream;
import org.opendaylight.raft.spi.SizedStreamSource;

public class SlicedMessageStateTest {
    @Test
    public void testMessageLargerThanMaxInt() throws IOException {
        final int sliceSize = 9_999_991;
        final long totalSize = 2_200_000_000L;
        final var source = new SizedStreamSource() {
            @Override
            public long size() {
                return totalSize;
            }

            @Override
            public InputStream openStream() {
                return new InputStream() {
                    private long remaining = totalSize;

                    @Override
                    public int read() {
                        if (remaining > 0) {
                            remaining--;
                            return 0;
                        }
                        return -1;
                    }

                    @Override
                    public int read(final byte[] bytes, final int off, final int len) {
                        Objects.checkFromIndexSize(off, len, bytes.length);
                        if (remaining <= 0) {
                            return -1;
                        }
                        final int count = len <= remaining ? len : (int) remaining;
                        Arrays.fill(bytes, off, off + count, (byte) 0);
                        remaining -= count;
                        return count;
                    }
                };
            }
        };

        final var fbos = mock(FileBackedOutputStream.class);
        doReturn(source).when(fbos).toStreamSource();

        try (var state = new SlicedMessageState<>(new StringIdentifier("large"), fbos, sliceSize, 1, "reply",
                t -> { }, "test")) {
            long offset = 0;
            int sliceIndex = 0;
            while (offset < totalSize) {
                final int expectedLen = (int) Math.min(sliceSize, totalSize - offset);
                final var slice = state.getNextSlice();
                sliceIndex++;
                assertEquals(expectedLen, slice.length);
                assertEquals(sliceIndex, state.getCurrentSliceIndex());
                offset += slice.length;
            }
            assertTrue(state.isLastSlice(sliceIndex));
            assertEquals(sliceIndex, state.getTotalSlices());
        }
    }

    @Test
    public void testShortReadInputStream() throws IOException {
        final var expected = new byte[100];
        for (int i = 0; i < expected.length; ++i) {
            expected[i] = (byte) i;
        }

        final var source = new SizedStreamSource() {
            @Override
            public long size() {
                return expected.length;
            }

            @Override
            public InputStream openStream() {
                return new InputStream() {
                    private int pos;

                    @Override
                    public int read() {
                        return pos < expected.length ? expected[pos++] & 0xff : -1;
                    }

                    @Override
                    public int read(final byte[] bytes, final int off, final int len) {
                        Objects.checkFromIndexSize(off, len, bytes.length);
                        if (pos >= expected.length) {
                            return -1;
                        }
                        final int count = Math.min(Math.min(len, 17), expected.length - pos);
                        System.arraycopy(expected, pos, bytes, off, count);
                        pos += count;
                        return count;
                    }
                };
            }
        };

        final var fbos = mock(FileBackedOutputStream.class);
        doReturn(source).when(fbos).toStreamSource();

        try (var state = new SlicedMessageState<>(new StringIdentifier("short"), fbos, 40, 1, "reply",
                t -> { }, "test")) {
            assertArrayEquals(Arrays.copyOfRange(expected, 0, 40), state.getNextSlice());
            assertArrayEquals(Arrays.copyOfRange(expected, 40, 80), state.getNextSlice());
            assertArrayEquals(Arrays.copyOfRange(expected, 80, 100), state.getNextSlice());
            assertTrue(state.isLastSlice(state.getCurrentSliceIndex()));
        }
    }
}
