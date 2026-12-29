/*
 * Copyright (c) 2021 PANTHEON.tech, s.r.o. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.controller.cluster.raft.spi;

import com.google.common.collect.ImmutableRangeSet;
import com.google.common.collect.Range;
import com.google.common.primitives.UnsignedLong;
import java.util.NavigableSet;
import java.util.TreeSet;
import org.eclipse.jdt.annotation.NonNull;
import org.opendaylight.yangtools.concepts.Mutable;

/**
 * A mutable {@link UnsignedLongSet}.
 */
public final class MutableUnsignedLongSet extends UnsignedLongSet implements Mutable {
    MutableUnsignedLongSet(final TreeSet<EntryImpl> ranges) {
        super(ranges);
    }

    public static @NonNull MutableUnsignedLongSet of() {
        return new MutableUnsignedLongSet(new TreeSet<>());
    }

    public static @NonNull MutableUnsignedLongSet of(final long... ulongs) {
        final var ret = MutableUnsignedLongSet.of();
        for (long longBits : ulongs) {
            ret.add(longBits);
        }
        return ret;
    }

    @Override
    public ImmutableUnsignedLongSet immutableCopy() {
        return ImmutableUnsignedLongSet.copyOf(this);
    }

    public void add(final long longBits) {
        addOne(trustedRanges(), new Entry1(longBits));
    }

    public void addAll(final UnsignedLongSet other) {
        final var ranges = trustedRanges();
        for (var range : other.trustedRanges()) {
            if (range.lowerBits() == range.upperBits()) {
                addOne(ranges, range);
            } else {
                addRange(ranges, range);
            }
        }
    }

    private static void addOne(final NavigableSet<EntryImpl> ranges, final EntryImpl range) {
        final long longBits = range.lowerBits();

        // We need Iterator.remove() to perform efficient merge below
        final var headIt = ranges.headSet(range, true).descendingIterator();
        if (headIt.hasNext()) {
            final var head = headIt.next();
            if (Long.compareUnsigned(head.upperBits(), longBits) >= 0) {
                // Already contained, this is a no-op
                return;
            }

            // Merge into head entry if possible
            if (head.upperBits() + 1 == longBits) {
                // We will be replacing head
                headIt.remove();

                // Potentially merge head entry and tail entry
                final var tailIt = ranges.tailSet(range, false).iterator();
                if (tailIt.hasNext()) {
                    final var tail = tailIt.next();
                    if (tail.lowerBits() - 1 == longBits) {
                        // Update tail.lowerBits to include contents of head
                        tailIt.remove();
                        ranges.add(tail.withLowerBits(head.lowerBits()));
                        return;
                    }
                }

                // Update head.upperBits
                ranges.add(head.withUpperBits(longBits));
                return;
            }
        }

        final var tailIt = ranges.tailSet(range, false).iterator();
        if (tailIt.hasNext()) {
            final var tail = tailIt.next();
            // Merge into tail entry if possible
            if (tail.lowerBits() - 1 == longBits) {
                // Update tail.lowerBits
                tailIt.remove();
                ranges.add(tail.withLowerBits(longBits));
                return;
            }
        }

        // No luck, store a new entry
        ranges.add(range);
    }

    private static void addRange(final NavigableSet<EntryImpl> ranges, final EntryImpl range) {
        long newLower = range.lowerBits();
        long newUpper = range.upperBits();

        final var floor = ranges.floor(range);
        if (floor != null) {
            final long floorUpper = floor.upperBits();
            if (Long.compareUnsigned(floorUpper, newUpper) >= 0) {
                // Already fully covered by floor
                return;
            }
            // floorUpper < newUpper guarantees floorUpper != -1L, so floorUpper + 1 cannot overflow
            if (Long.compareUnsigned(floorUpper + 1, newLower) >= 0) {
                ranges.remove(floor);
                newLower = floor.lowerBits();
            }
        }

        final var tailIt = ranges.tailSet(new Entry1(newLower), true).iterator();
        while (tailIt.hasNext()) {
            final var next = tailIt.next();
            if (newUpper != -1L && Long.compareUnsigned(next.lowerBits(), newUpper + 1) > 0) {
                break;
            }
            tailIt.remove();
            if (Long.compareUnsigned(next.upperBits(), newUpper) > 0) {
                newUpper = next.upperBits();
                break;
            }
        }

        ranges.add(new EntryN(newLower, newUpper));
    }

    // Provides compatibility with RangeSet<UnsignedLong> using [lower, upper + 1)
    public ImmutableRangeSet<UnsignedLong> toRangeSet() {
        final var builder = ImmutableRangeSet.<UnsignedLong>builder();
        for (var entry : trustedRanges()) {
            builder.add(Range.closedOpen(
                UnsignedLong.fromLongBits(entry.lowerBits()), UnsignedLong.fromLongBits(entry.upperBits() + 1)));
        }
        return builder.build();
    }
}
