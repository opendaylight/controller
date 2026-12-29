/*
 * Copyright (c) 2023 PANTHEON.tech, s.r.o. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.controller.cluster.raft.behaviors;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.Objects;
import org.junit.jupiter.api.Test;
import org.opendaylight.raft.spi.SizedStreamSource;

class LeaderInstallSnapshotStateTest {
    // Prime number on purpose
    private static final int CHUNK_SIZE = 9_999_991;
    // More than Integer.MAX_VALUE
    private static final long SIZE = 4_294_967_294L;

    @Test
    void testSnapshotLongerThanInteger() throws IOException {
        try (var fts = new LeaderInstallSnapshotState(CHUNK_SIZE, "test")) {
            fts.setSnapshotBytes(new MockByteSource(SIZE));

            int chunkIndex = 0;
            long offset = 0;
            long expectedChunkSize = CHUNK_SIZE;
            while (offset < SIZE) {
                offset = offset + CHUNK_SIZE;
                if (offset > SIZE) {
                    // We reached last chunk
                    expectedChunkSize = CHUNK_SIZE - (offset - SIZE);
                    offset = SIZE;
                }
                chunkIndex ++;
                final byte[] chunk = fts.getNextChunk();
                assertEquals(expectedChunkSize, chunk.length);
                assertEquals(chunkIndex, fts.getChunkIndex());
                fts.markSendStatus(true);
                if (!fts.isLastChunk(chunkIndex)) {
                    fts.incrementChunkIndex();
                }
            }

            assertEquals(chunkIndex, fts.getTotalChunks());
        }
    }

    @Test
    void testShortReadInputStream() throws IOException {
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
                        // Simulate block-bounded streams (e.g., LZ4FrameInputStream) returning short reads
                        final int count = Math.min(Math.min(len, 17), expected.length - pos);
                        System.arraycopy(expected, pos, bytes, off, count);
                        pos += count;
                        return count;
                    }
                };
            }
        };

        try (var fts = new LeaderInstallSnapshotState(40, "short-read-test")) {
            assertTrue(fts.toString().contains("snapshotSize=-1"));
            fts.setSnapshotBytes(source);

            assertArrayEquals(Arrays.copyOfRange(expected, 0, 40), fts.getNextChunk());
            fts.markSendStatus(true);
            fts.incrementChunkIndex();

            assertArrayEquals(Arrays.copyOfRange(expected, 40, 80), fts.getNextChunk());
            fts.markSendStatus(true);
            fts.incrementChunkIndex();

            assertArrayEquals(Arrays.copyOfRange(expected, 80, 100), fts.getNextChunk());
            fts.markSendStatus(true);
            assertTrue(fts.isLastChunk(fts.getChunkIndex()));
        }
    }

    private static final class MockByteSource implements SizedStreamSource {
        private final long size;

        private MockByteSource(final long size) {
            this.size = size;
        }

        @Override
        public long size() {
            return size;
        }

        @Override
        public InputStream openStream() {
            return new MockInputStream(size);
        }
    }

    private static final class MockInputStream extends InputStream {
        private long remaining;

        MockInputStream(final long size) {
            remaining = size;
        }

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
    }
}
