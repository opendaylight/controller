/*
 * Copyright (c) 2024 PANTHEON.tech, s.r.o. and others.  All rights reserved.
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

import static com.google.common.base.Verify.verify;
import static java.util.Objects.requireNonNull;

import io.netty.buffer.ByteBuf;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.channels.FileChannel;
import org.eclipse.jdt.annotation.NonNull;

/**
 * A {@link StorageLevel#DISK} implementation of {@link FileReader}. Maintains an internal buffer.
 */
final class DiskFileReader extends FileReader {
    private final FileChannel channel;

    private ByteBuf buffer;
    // tracks where memory's first available byte maps to in terms of FileChannel.position()
    private int bufferPosition;

    // Note: take ownership of the buffer
    DiskFileReader(final SegmentFile file, final ByteBuf buffer) {
        super(file);
        this.buffer = requireNonNull(buffer);
        channel = file.channel();
        bufferPosition = 0;
    }

    @Override
    void invalidateCache() {
        buffer.clear();
        bufferPosition = 0;
    }

    @Override
    ByteBuf read(final int position, final int size) {
        // calculate logical seek distance between buffer's first byte and position and split flow between
        // forward-moving and backwards-moving code paths.
        final int seek = position - bufferPosition;
        return seek >= 0 ? forwardAndRead(seek, position, size) : rewindAndRead(-seek, position, size);
    }

    @Override
    void release() {
        final var local = buffer;
        if (local != null) {
            buffer = null;
            local.release();
        }
    }

    private @NonNull ByteBuf forwardAndRead(final int seek, final int position, final int size) {
        final int remaining = buffer.writerIndex() - seek;
        if (remaining <= 0) {
            buffer.clear();
            readAtLeast(position, size);
            return setAndSlice(position, size);
        }

        final int missing = size - remaining;
        if (missing <= 0) {
            // fast path: we have the requested region
            return buffer.slice(seek, size).asReadOnly();
        }

        // We need to read more data, but let's salvage what we can:
        // - discard bytes before seek so [seek, writerIndex) moves to the beginning of buffer
        // - read the remaining missing bytes starting at position + remaining
        buffer.setIndex(seek, buffer.writerIndex()).discardReadBytes();
        readAtLeast(position + remaining, missing);
        return setAndSlice(position, size);
    }

    private @NonNull ByteBuf rewindAndRead(final int rewindBy, final int position, final int size) {
        // TODO: Lazy solution. To be super crisp, we want to find out how much of the buffer we can salvage and
        //       do all the limit/position fiddling before and after read. Right now let's just flow the buffer up and
        //       read it.
        buffer.clear();
        readAtLeast(position, size);
        return setAndSlice(position, size);
    }

    private void readAtLeast(final int readPosition, final int readAtLeast) {
        final int bytesRead;
        try {
            bytesRead = buffer.writeBytes(channel, readPosition, readAtLeast);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        verify(bytesRead >= readAtLeast, "Short read %s, expected %s", bytesRead, readAtLeast);
    }

    private @NonNull ByteBuf setAndSlice(final int position, final int size) {
        bufferPosition = position;
        return buffer.slice(0, size).asReadOnly();
    }
}
