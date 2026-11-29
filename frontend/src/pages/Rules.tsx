import { BookOpen } from 'lucide-react'
import type { ReactNode } from 'react'

type Item = ReactNode | { text: ReactNode; sub: ReactNode[] }

/**
 * The official rules, word for word from the organizers' document ("SAMP CUP 2025: Official
 * Rules"), with the owner's three changes of 2026-11-28: a 12-minute timer (not 10), first to
 * 11 (no win by 2), and the closing parenthesis in Timeouts. Do not reword them otherwise.
 */
const RULES: [string, Item[]][] = [
  [
    '1. Starting the Game',
    [
      'The serve must be diagonal, landing in the opponent’s service court.',
      'The ball must clear the non-volley zone (the “kitchen”) on the serve.',
    ],
  ],
  [
    '2. Serving',
    [
      "The server's feet must stay behind the baseline.",
      {
        text: 'You can serve the ball two ways:',
        sub: [
          <>
            <strong>Volley serves</strong> – Hit the ball out of the air before it bounces. Must serve underhand and the ball
            must be hit below your waist.
          </>,
          <>
            <strong>Drop serve</strong> – Let the ball bounce once on the ground, then hit it to serve. The ball can be hit at
            any height after the bounce.
          </>,
        ],
      },
      'In doubles, each player on the team gets to serve before a “side out” (except the first service of the game).',
      'If the ball touches any part of a line, it is in (except the kitchen line on a serve).',
    ],
  ],
  [
    '3. Scoring',
    [
      'Only the serving team scores points (traditional scoring).',
      <>
        Games are played to <strong>11 points</strong>, or until the <strong>12-minute timer</strong> expires. If the timer
        runs out and the score is tied, <strong>the next point wins</strong>.
      </>,
      'Score in doubles is called: server’s score – receiver’s score – server number (1 or 2).',
    ],
  ],
  [
    '4. Two-Bounce Rule',
    [
      'After the serve, the receiving team must let the ball bounce once before returning.',
      'Then the serving team must also let it bounce once before hitting.',
      'After those two bounces, volleys (hitting out of the air) are allowed.',
    ],
  ],
  [
    '5. Non-Volley Zone (“Kitchen”)',
    [
      'Players cannot volley (hit the ball in the air) while standing in the kitchen or touching the kitchen line.',
      {
        text: 'When can you step into the kitchen',
        sub: [
          'You can enter or stand in the kitchen anytime.',
          'You cannot volley (hit the ball before it bounces) while standing in or touching the kitchen or its line.',
          'After the ball bounces into the kitchen, you’re free to go in and hit it.',
        ],
      },
    ],
  ],
  [
    '6. Faults (things that end the rally)',
    [
      'Ball lands out of bounds.',
      'The ball hits the net and doesn’t go over.',
      'Ball lands in the kitchen on a serve.',
      'Volleying while in the kitchen or stepping into the kitchen after a volley.',
      'Ball bounces twice on one side.',
      'Player touches the net, posts, or opponent’s court.',
    ],
  ],
  [
    '7. Line Calls/Legal Shots',
    [
      'If the ball touches any part of a line, it is in (except the kitchen line on a serve).',
      'Players are responsible for calling their own lines and giving opponents the benefit of doubt.',
      'Players are allowed to step outside the court to hit the ball, and around-the-post shots are legal as long as the ball lands in the opponent’s court without touching the net post.',
    ],
  ],
  [
    '8. Timeouts',
    ['In casual play, teams can take a quick break if needed. (Official rules: one 30 second timeout per game to 11.)'],
  ],
  ['9. Sportsmanship', ['Fair play and honesty are expected. Doubtful calls should favor the opponent.', 'No trash talk']],
]

const isSub = (item: Item): item is { text: ReactNode; sub: ReactNode[] } =>
  typeof item === 'object' && item !== null && 'sub' in item

/** The official rules, for players and staff (public). */
export default function Rules() {
  return (
    <article className="doc" aria-labelledby="rules-title">
      <header className="doc-head">
        <BookOpen size={28} />
        <h1 id="rules-title">Official Rules</h1>
      </header>
      {RULES.map(([title, items]) => (
        <section key={title} className="card doc-section" aria-label={title}>
          <h2>{title}</h2>
          <ul>
            {items.map((item, i) =>
              isSub(item) ? (
                <li key={i}>
                  {item.text}
                  <ul className="doc-sub">
                    {item.sub.map((sub, j) => (
                      <li key={j}>{sub}</li>
                    ))}
                  </ul>
                </li>
              ) : (
                <li key={i}>{item}</li>
              ),
            )}
          </ul>
        </section>
      ))}
    </article>
  )
}
