/*
 * Copyright (c) 2019 PANTHEON.tech, s.r.o. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.raft.spi;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.Test;

class ChunkedOutputStreamTest {
    private static final int INITIAL_SIZE = 256;
    private static final int MAX_ARRAY_SIZE = 256 * 1024;

    private final ChunkedOutputStream stream = new ChunkedOutputStream(INITIAL_SIZE, MAX_ARRAY_SIZE);

    @Test
    void testBasicWrite() throws Exception {
        for (int i = 0; i < INITIAL_SIZE; ++i) {
            stream.write(i);
        }

        final byte[] chunk = assertFinishedStream(INITIAL_SIZE, 1).get(0);
        assertEquals(INITIAL_SIZE, chunk.length);
        for (int i = 0; i < INITIAL_SIZE; ++i) {
            assertEquals((byte) i, chunk[i]);
        }
    }

    @Test
    void testBasicLargeWrite() throws Exception {
        final var array = createArray(INITIAL_SIZE);
        stream.write(array);
        final var chunk = assertFinishedStream(INITIAL_SIZE, 1).get(0);
        assertArrayEquals(array, chunk);
    }

    @Test
    void testGrowWrite() throws Exception {
        for (int i = 0; i < INITIAL_SIZE * 2; ++i) {
            stream.write(i);
        }

        final var chunk = assertFinishedStream(INITIAL_SIZE * 2, 1).get(0);
        assertEquals(INITIAL_SIZE * 2, chunk.length);
        for (int i = 0; i < INITIAL_SIZE * 2; ++i) {
            assertEquals((byte) i, chunk[i]);
        }
    }

    @Test
    void testGrowLargeWrite() throws Exception {
        final byte[] array = createArray(INITIAL_SIZE * 2);
        stream.write(array);
        final byte[] chunk = assertFinishedStream(INITIAL_SIZE * 2, 1).get(0);
        assertArrayEquals(array, chunk);
    }

    @Test
    void testTwoChunksWrite() throws Exception {
        int size = MAX_ARRAY_SIZE + 1;
        for (int i = 0; i < size; ++i) {
            stream.write(i);
        }

        int counter = 0;
        for (byte[] chunk : assertFinishedStream(size, 2)) {
            for (byte actual : chunk) {
                assertEquals((byte) counter++, actual);
            }
        }
    }

    @Test
    void testMaxInitialCapacityTwoChunks() throws Exception {
        final int size = MAX_ARRAY_SIZE + 1;
        final var expected = createArray(size);
        final var maxInitial = new ChunkedOutputStream(MAX_ARRAY_SIZE, MAX_ARRAY_SIZE);
        try {
            maxInitial.write(expected);
        } finally {
            maxInitial.close();
        }

        final var array = maxInitial.toByteArray();
        assertEquals(size, array.size());
        assertEquals(2, array.chunks().size());
        assertEquals(MAX_ARRAY_SIZE, array.chunks().get(0).length);
        assertEquals(1, array.chunks().get(1).length);

        try (var in = array.openStream()) {
            assertEquals(expected[0] & 0xff, in.read());
            assertEquals(size - 1, in.available());
        }
        try (var in = array.openStream()) {
            assertArrayEquals(expected, in.readAllBytes());
        }
    }

    @Test
    void testInputStreamNonPositiveSkip() throws Exception {
        final var expected = createArray(MAX_ARRAY_SIZE + 1);
        stream.write(expected);
        stream.close();

        final var array = stream.toByteArray();
        try (var in = array.openStream()) {
            assertEquals(0L, in.skip(0L));
            assertEquals(0L, in.skip(-1L));
            assertEquals(0L, in.skip(Long.MIN_VALUE));
            assertEquals(expected.length, in.available());
            assertArrayEquals(expected, in.readAllBytes());
        }
    }

    private List<byte[]> assertFinishedStream(final int expectedSize, final int expectedChunks) {
        stream.close();
        final var array = stream.toByteArray();
        assertEquals(expectedSize, array.size());

        final var chunks = array.chunks();
        assertEquals(expectedChunks, chunks.size());
        return chunks;
    }

    private static byte[] createArray(final int size) {
        final var array = new byte[size];
        for (int i = 0; i < size; ++i) {
            array[i] = (byte) i;
        }
        return array;
    }
}
