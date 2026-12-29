/*
 * Copyright (c) 2026 Niraj Bajpai and others.  All rights reserved.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 * http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package org.opendaylight.raft.journal;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;

import io.netty.buffer.ByteBuf;
import io.netty.buffer.UnpooledByteBufAllocator;
import java.nio.ByteBuffer;
import java.nio.file.Path;
import java.util.Arrays;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class DiskFileReaderTest {
    @Test
    void testSequentialOverlappingAndRewindReads(@TempDir final Path tempDir) throws Exception {
        final int segmentSize = 512;
        final var descriptor = SegmentDescriptor.builder()
            .withId(1)
            .withIndex(1)
            .withMaxSegmentSize(segmentSize)
            .withMaxEntries(128)
            .withUpdated(0)
            .build();

        final var segmentFile = SegmentFile.createNew("test", tempDir, UnpooledByteBufAllocator.DEFAULT, descriptor);
        try {
            final var payload = new byte[segmentSize];
            for (int i = SegmentDescriptor.BYTES; i < segmentSize; ++i) {
                payload[i] = (byte) (i & 0xff);
            }
            segmentFile.channel().write(
                ByteBuffer.wrap(payload, SegmentDescriptor.BYTES, segmentSize - SegmentDescriptor.BYTES),
                SegmentDescriptor.BYTES);

            final var buffer = UnpooledByteBufAllocator.DEFAULT.heapBuffer(64, 64);
            final var reader = new DiskFileReader(segmentFile, buffer);
            try {
                // Initial read
                assertSliceEquals(payload, 64, 16, reader.read(64, 16));
                // Fast-path cached sub-region read
                assertSliceEquals(payload, 68, 8, reader.read(68, 8));
                // Overlapping forward read (salvages [72..80), reads [80..92))
                assertSliceEquals(payload, 72, 20, reader.read(72, 20));
                // Disjoint forward read beyond current buffer
                assertSliceEquals(payload, 128, 16, reader.read(128, 16));
                // Backward rewind read
                assertSliceEquals(payload, 80, 16, reader.read(80, 16));
                // Read after cache invalidation
                reader.invalidateCache();
                assertSliceEquals(payload, 64, 16, reader.read(64, 16));
            } finally {
                reader.release();
            }
        } finally {
            segmentFile.close();
        }
    }

    private static void assertSliceEquals(final byte[] expected, final int offset, final int length,
            final ByteBuf actual) {
        final var bytes = new byte[actual.readableBytes()];
        actual.getBytes(actual.readerIndex(), bytes);
        assertArrayEquals(Arrays.copyOfRange(expected, offset, offset + length), bytes);
    }
}
