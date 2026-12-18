"""브라우저에서 AI 와 대전하는 간단한 화면. 이 PC 안에서만 열린다.

  python -m trainer.ui              # 가장 최근에 학습한 AI
  python -m trainer.ui --run stage1
"""
import argparse
import glob
import json
import os
import queue
import random
import re
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import default_run_dir
from .fighter import Fighter, describe
from .setpool import SetPool
from .simlib import Battle, Mon, get_dex

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ui.html')
CAT = {'Physical': '물리', 'Special': '특수', 'Status': '변화'}
STAT = {'hp': 'HP', 'atk': '공격', 'def': '방어', 'spa': '특공', 'spd': '특방', 'spe': '스피드',
        'accuracy': '명중', 'evasion': '회피'}
WEATHER = {'sun': '쾌청', 'rain': '비', 'sand': '모래바람', 'snow': '눈'}
TERRAIN = {'electric': '일렉트릭필드', 'grassy': '그래스필드', 'psychic': '사이코필드', 'misty': '미스트필드'}
COND = {'stealthrock': '스텔스록', 'spikes': '압정뿌리기', 'toxicspikes': '독압정', 'stickyweb': '끈적끈적네트',
        'tailwind': '순풍', 'reflect': '리플렉터', 'lightscreen': '빛의장막', 'auroraveil': '오로라베일'}


class Stop(Exception):
    """새 판을 시작해서 이 판을 버릴 때."""


def move_info(mid, pp=None):
    d = get_dex()
    m = d.moves[mid]
    return {'name': d.name_move(mid), 'type': m['type'], 'type_ko': d.name_type(m['type']), 'cat': CAT[m['category']],
            'power': m['basePower'] or None, 'acc': None if m['accuracy'] is True else m['accuracy'], 'pp': pp}


def set_info(p, rules):
    d = get_dex()
    m = Mon(p, rules)
    mega = m.can_mega()
    return {'name': d.name_species(p.species), 'types': m.types, 'types_ko': [d.name_type(t) for t in m.types],
            'item': d.name_item(p.item) if p.item else '없음', 'ability': d.name_ability(p.ability),
            'mega': d.name_species(mega) if mega else None, 'moves': [move_info(x) for x in p.moves],
            'stats': {STAT[k]: v for k, v in m.stats.items()}}


class Opponent(Fighter):
    """사람이 고르기 전에 미리 생각을 끝내 두는 AI. 사람의 선택은 절대 보지 않는다."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.ready = None

    def prepare(self, battle, side):
        if not battle.forced(side):
            self.ready = (battle.turn, super().choose_action(battle, side))

    def choose_action(self, battle, side):
        if self.ready and self.ready[0] == battle.turn:
            a, self.ready = self.ready[1], None
            return a
        return super().choose_action(battle, side)


class Human:
    """화면의 버튼을 기다리는 사람."""

    def __init__(self, game):
        self.game = game

    def choose_team(self, battle, side):
        picks = self.game.ask('team', [])
        return picks

    def choose_action(self, battle, side):
        g = self.game
        g.thinking = True
        g.ai.prepare(battle, 1)
        g.thinking = False
        if g.ai.win_rate is not None:
            g.rates.append(round(1 - g.ai.win_rate, 4))
            g.notes.append({'turn': battle.turn, 'plan': [
                [describe(battle, 1, a), round(p, 3)] for p, a in g.ai.strategy if p >= 0.03]})
        legal = battle.legal_actions(side)
        me, foe = battle.sides[side], battle.sides[1 - side].active
        opts = []
        for a in legal:
            o = {'kind': a.kind, 'mega': a.mega, 'label': describe(battle, side, a)}
            if a.kind == 'move' and a.index >= 0:
                mid, pp = me.active.moves[a.index]
                o['move'] = move_info(mid, pp)
                if battle.dex.moves[mid]['category'] != 'Status' and not foe.fainted:
                    o['eff'] = battle._type_eff(battle._move_type(me.active, mid, battle.dex.moves[mid]), foe, mid)
            elif a.kind == 'switch':
                o['slot'] = a.index
            opts.append(o)
        return legal[g.ask('action', opts)]

    def choose_switch(self, battle, side):
        bench = battle.sides[side].bench()
        opts = [{'kind': 'switch', 'slot': i, 'label': f'교체({battle.sides[side].mons[i].name})'} for i in bench]
        return bench[self.game.ask('switch', opts)]


class ScreenBattle(Battle):
    """로그에서 상대의 정확한 HP 숫자와 선출을 가린다 (실제 게임처럼 % 만)."""

    def say(self, msg):
        if '의 선출:' in msg:
            return
        msg = re.sub(r'\d+\((\d+)%\) 감소', r'\1% 감소', msg)
        msg = re.sub(r'\((\d+), (\d+)%\)', r'(\2%)', msg)
        msg = re.sub(r'체력을 \d+ 회복', '체력을 회복', msg)
        msg = re.sub(r'\s*\(남은 HP [^)]*\)|\s*\(HP [^)]*\)|\s*남은 HP \d+/\d+', '', msg)
        msg = re.sub(r'대신 받았다! \(\d+\)', '대신 받았다!', msg)
        self.log.append(msg.strip('\n'))


class Game:
    def __init__(self, app, mine, theirs):
        self.app, self.teams = app, (mine, theirs)
        self.answers = queue.Queue()
        self.pending, self.ticket = None, 0
        self.thinking, self.stopped, self.error = False, False, None
        self.rates, self.notes = [], []
        rng = random.Random()
        self.ai = Opponent(app.pool, app.net, seed=rng.random(), dets=8, iters=200)
        self.b = ScreenBattle(mine, theirs, Human(self), self.ai, rules=app.pool.rules, seed=rng.random(),
                              names=('나', '상대'))
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.b.run()
        except Stop:
            pass
        except Exception:
            self.error = traceback.format_exc()
            print(self.error)

    def ask(self, kind, options):
        self.ticket += 1
        self.pending = {'kind': kind, 'options': options, 'ticket': self.ticket}
        while True:
            t, v = self.answers.get()
            if self.stopped:
                raise Stop
            if t != self.ticket:
                continue            # 두 번 눌린 버튼은 무시
            ok = (isinstance(v, list) and len(v) == 3 and len(set(v)) == 3 and all(x in range(6) for x in v)) \
                if kind == 'team' else (isinstance(v, int) and 0 <= v < len(options))
            if ok:
                self.pending = None
                return v

    def stop(self):
        self.stopped = True
        self.answers.put((None, None))

    def view(self):
        b, d, rules = self.b, get_dex(), self.app.pool.rules
        out = {'pending': self.pending, 'log': b.log, 'ended': b.ended, 'turn': b.turn, 'error': self.error,
               'rates': self.rates, 'thinking': self.thinking or (self.pending is None and not b.ended and not self.error),
               'my_team': [set_info(p, rules) for p in self.teams[0]],
               'foe_team': [{'name': d.name_species(p.species), 'types': d.species[p.species]['types'],
                             'types_ko': [d.name_type(t) for t in d.species[p.species]['types']]} for p in self.teams[1]]}
        if b.ended:
            out['winner'] = b.winner
            out['notes'] = self.notes
            out['foe_sets'] = [dict(set_info(p, rules), picked=i in b.sides[1].picks) for i, p in enumerate(self.teams[1])]
        if not all(s.active for s in b.sides):
            return out

        def common(m):
            return {'name': m.name, 'types': m.types, 'types_ko': [d.name_type(t) for t in m.types],
                    'hp_pct': round(m.hp_pct, 1), 'status': m.status, 'mega': m.mega,
                    'boosts': {STAT[k]: v for k, v in m.boosts.items() if v}}

        def conds(s):
            return [COND[k] + (f' {v}' if k in ('spikes', 'toxicspikes') and v is not True else '')
                    for k, v in s.conditions.items() if k in COND and v]
        me, foe = b.sides
        out['me'] = {'conds': conds(me), 'mons': [dict(
            common(m), active=m is me.active, hp=m.hp, maxhp=m.maxhp, item=d.name_item(m.item) if m.item else '없음',
            ability=d.name_ability(m.ability), moves=[move_info(x, pp) for x, pp in m.moves]) for m in me.mons]}
        out['foe'] = {'conds': conds(foe), 'left': len(foe.alive()), 'mons': [dict(
            common(m), active=m is foe.active,
            # 드러난 정보만: 도구는 공개됐거나 처음과 달라졌을 때(소모, 떨어뜨림)
            item=(d.name_item(m.item) if m.item else '없음') if (m.revealed_item or m.item != m.set.item or m.mega) else None,
            ability=d.name_ability(m.ability) if (m.revealed_ability or m.mega) else None,
            moves=[d.name_move(x) for x in sorted(m.revealed_moves)]) for m in foe.mons if m.seen]}
        out['field'] = [x for x in (WEATHER.get(b.weather), TERRAIN.get(b.terrain), '트릭룸' if b.trickroom else None) if x]
        return out


class App:
    def __init__(self, run):
        with open(os.path.join(run, 'state.json'), encoding='utf-8') as f:
            state = json.load(f)
        self.net = sorted(glob.glob(os.path.join(run, 'nets', 'gen*.npz')))[-1]
        self.gen = state['gen']
        self.pool = SetPool(state['config']['stage'], state['config']['features'])
        self.top = [p['team'] for p in state['population'][:5]]
        self.rng = random.Random()
        self.game = None
        self.lock = threading.Lock()

    def menu(self):
        r = self.pool.rules
        return {'gen': self.gen, 'top': [[set_info(s, r) for s in self.pool.to_team(t)] for t in self.top],
                'pool': [dict(set_info(self.pool.to_set(self.pool.gene(k)), r), key=k) for k in self.pool.keys]}

    def new(self, req):
        kind = req.get('kind')
        if kind == 'top' and self.top:
            mine = self.top[int(req['index']) % len(self.top)]
        elif kind == 'custom':
            keys = req['keys']
            if len(keys) != 6 or any(k not in self.pool.data for k in keys):
                raise ValueError('6마리를 골라 주세요.')
            mine = self.pool.repair([self.pool.gene(k) for k in keys])
            if not mine:
                raise ValueError('같은 포켓몬(메가 포함)이 겹치거나 도구가 겹쳐서 만들 수 없는 파티예요.')
        else:
            mine = self.pool.random_team(self.rng)
        others = [t for t in self.top if t is not mine]         # 같은 파티끼리 붙지 않게
        theirs = self.rng.choice(others) if others and req.get('foe') != 'random' else self.pool.random_team(self.rng)
        with self.lock:
            if self.game:
                self.game.stop()
            self.game = Game(self, self.pool.to_team(mine), self.pool.to_team(theirs))


def handler(app, port):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype='application/json'):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype + '; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def local(self):    # 다른 웹사이트가 이 화면을 조작하지 못하게
            return self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')

        def do_GET(self):
            if not self.local():
                return self.send(403, {})
            if self.path == '/':
                with open(PAGE, 'rb') as f:
                    return self.send(200, f.read(), 'text/html')
            if self.path == '/menu':
                return self.send(200, app.menu())
            if self.path == '/state':
                return self.send(200, app.game.view() if app.game else {'none': True})
            self.send(404, {})

        def do_POST(self):
            if not self.local() or self.headers.get('Content-Type') != 'application/json':
                return self.send(403, {})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                if self.path == '/new':
                    app.new(req)
                elif self.path == '/act' and app.game:
                    app.game.answers.put((req['ticket'], req['value']))
                self.send(200, {'ok': True})
            except (ValueError, KeyError, TypeError) as e:
                self.send(400, {'error': str(e)})
    return H


class Server(ThreadingHTTPServer):
    allow_reuse_address = False     # 윈도우에서 다른 프로그램이 쓰는 포트에 겹쳐 열리는 것을 막는다


def open_server(app, port):
    for p in range(port, port + 20):
        try:
            return Server(('127.0.0.1', p), handler(app, p)), p
        except OSError:
            continue
    raise SystemExit('빈 포트를 찾지 못했어요. --port 로 다른 번호를 주세요.')


def latest_run(out):
    runs = glob.glob(os.path.join(out, '*', 'state.json'))
    if not runs:
        raise SystemExit(f'{out} 에 학습한 AI가 없어요. 먼저 학습을 한 번 돌려 주세요.')
    return os.path.dirname(max(runs, key=os.path.getmtime))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run')
    ap.add_argument('--out', default=default_run_dir())
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--no-open', action='store_true')
    a = ap.parse_args()
    run = os.path.join(a.out, a.run) if a.run else latest_run(a.out)
    app = App(run)
    srv, port = open_server(app, a.port)
    url = f'http://127.0.0.1:{port}/'
    print(f'{os.path.basename(run)} {app.gen}세대 AI 준비 완료. 브라우저에서 {url} 을 여세요. 끝내려면 이 창을 닫으면 돼요.', flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
