package cn.hotel.ops;

import java.time.Instant;
import org.springframework.stereotype.Component;

/** Shared time boundary for patrol scanning and delivery; replaceable in isolated time-boundary tests. */
@Component
class PatrolReminderClock { Instant now(){return Instant.now();} }
