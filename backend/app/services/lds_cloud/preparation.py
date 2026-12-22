"""The order of a new machine's preparation: what waits for what, and what runs at the same time.

``profile.plan`` lists the steps. ``arrange`` gives each one its lane, a line where only so many run at
once, and the steps it waits for. LDS restarts there once, for its plugins and the person's own base,
and nothing may run meanwhile: the installations that restart would delay start after it, unless the
work on its way from the computer leaves them the time to finish before.
"""
import threading
from collections import Counter

# Setup lines up what cannot be installed together (pip) by itself.
LANES = {'work': 1, 'plugins': 1, 'setup': 3, 'models': 2, 'datasets': 1}
_LANE = {'plugin': 'plugins', 'setup': 'setup', 'trainer': 'setup', 'model': 'models', 'dataset': 'datasets'}
LOOK = 5                      # seconds between two looks at the time left before the restart


def arrange(steps):
    """The steps with their ``lane`` and what they wait for (``after``). ``early``: what is enough to
    start before the restart, when there is time."""
    ids, restart = {}, next((at for at, step in enumerate(steps) if step['kind'] == 'apply'), None)
    for step in steps:
        ids.setdefault(step['kind'], set()).add(step['id'])
    restored, copied = ids.get('restore', set()), ids.get('settings', set())
    out = []
    for at, step in enumerate(steps):
        kind, early = step['kind'], None
        if kind == 'restore':
            after = set()
        elif kind == 'settings':
            after = restored
        elif kind in ('plugin', 'work'):
            after = restored | copied
        elif kind == 'apply':
            after = restored | copied | ids.get('plugin', set()) | ids.get('work', set())
        elif restart is None:
            after = restored | copied
        else:
            after = {steps[restart]['id']}
            if kind == 'model' or at < restart:          # a Setup item listed after it is a plugin's own
                early = restored | copied
        out.append({**step, 'lane': _LANE.get(kind, 'work'), 'after': after, 'early': early, 'alone': kind == 'apply'})
    return out


def startable(steps, done, running, left=0):
    """The steps to start now, given the ids that are done and those that run. ``left``: how many
    seconds the restart is still away."""
    waiting = [step for step in steps if step['id'] not in done and step['id'] not in running]
    alone = [step for step in waiting if step['alone'] and step['after'] <= done]
    if alone:
        return [] if running else alone[:1]
    if any(step['alone'] for step in steps if step['id'] in running):
        return []
    used, out = Counter(step['lane'] for step in steps if step['id'] in running), []
    for step in waiting:
        fits = step['early'] is not None and step['early'] <= done and (step.get('seconds') or 0) <= left
        if (step['after'] <= done or fits) and used[step['lane']] < LANES[step['lane']]:
            used[step['lane']] += 1
            out.append(step)
    return out


def duration(steps):
    """How long these steps take together, each one having its own ``seconds``."""
    done, ends, now = set(), {}, 0
    kinds = {step['id']: step['kind'] for step in steps}
    while True:
        left = max((end - now for step, end in ends.items() if kinds[step] == 'work'), default=0)
        for step in startable(steps, done, set(ends), left):
            ends[step['id']] = now + (step.get('seconds') or 0)
        if not ends:
            return round(now)
        first = min(ends, key=ends.get)
        now = ends.pop(first)
        done.add(first)


class Runner:
    """Runs the steps, several at once. ``run(step)`` does one and says how it ended by returning or by
    raising; an exception of ``lost`` stops everything (the machine is gone): no other step starts,
    and ``go`` raises it once those that run are over."""

    def __init__(self, steps, done, run, *, lost, left=lambda: 0):
        self.steps, self.done, self.run, self.lost, self.left = steps, set(done), run, lost, left
        self.running, self.stopped = set(), None
        self.change = threading.Condition()

    def go(self):
        with self.change:
            while True:
                if self.stopped is None:
                    for step in startable(self.steps, self.done, self.running, self.left()):
                        self.running.add(step['id'])
                        threading.Thread(target=self._one, args=(step,), daemon=True,
                                         name='lds-cloud-' + step['lane']).start()
                if not self.running:
                    break
                self.change.wait(LOOK)
        if self.stopped is not None:
            raise self.stopped

    def _one(self, step):
        problem = None
        try:
            self.run(step)
        except Exception as exc:          # what is not `lost` is a mistake of ours: the page says it stopped
            problem = exc
        with self.change:
            self.running.discard(step['id'])
            if problem is None:
                self.done.add(step['id'])
            elif self.stopped is None or not isinstance(self.stopped, self.lost):
                self.stopped = problem
            self.change.notify_all()
