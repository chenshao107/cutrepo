"""The editor and Python scripts share this object model and commit boundary."""
from copy import deepcopy
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import uuid

from . import audio, layers, locations
from . import scene
from .assets import Assets
from .timeline import Timeline
from . import ui


class Component:
    """Named properties backed by the live project. Never silently add attributes."""
    __slots__ = ('_read', '_write')

    def __init__(self, read, write):
        object.__setattr__(self, '_read', read)
        object.__setattr__(self, '_write', write)

    def as_dict(self):
        return deepcopy(self._read())

    def __getitem__(self, name):
        return self._read()[name]

    def __setitem__(self, name, value):
        if name not in self._read():
            raise KeyError(name)
        self._write(name, value)

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        if name not in self._read():
            raise AttributeError(name)
        self._write(name, value)


@dataclass(frozen=True)
class Object:
    project: "Project" = field(repr=False)
    id: str
    kind: str
    name: str
    prototype: str | None = None
    anchor: str | None = None
    script: str | None = None
    components: dict = field(default_factory=dict, repr=False)

    @property
    def parent(self):
        return self.project._tracks.get(self.id, {}).get('parent')

    @property
    def clip_id(self):
        return self.project._tracks.get(self.id, {}).get('clipId')

    def describe(self):
        return dict(parent=self.parent, clipId=self.clip_id,
                    group=deepcopy(self.project.groups.get(self.id)), id=self.id, name=self.name, kind=self.kind, prototype=self.prototype,
                    anchor=self.anchor, script=self.script,
                    components={k: v.as_dict() for k, v in self.components.items()})

    def __getattr__(self, name):
        if name == 'texts':  # Public alias for existing projects, no second state.
            name = 'sources'
        if name in self.components:
            return self.components[name]
        raise AttributeError(name)

    def duplicate(self, *, with_attached=False):
        return self.project.duplicate(self.id, with_attached=with_attached)

    def delete(self):
        self.project.delete(self.id)


class Project:
    @classmethod
    def open(cls, root='.'):
        """Inspect trusted code in a fresh interpreter, retaining only editable data."""
        store = scene.Store(root)
        if not (store.root / 'main.py').is_file():
            raise FileNotFoundError(f'缺少 {store.root}/main.py')
        with TemporaryDirectory() as folder:
            manifest = Path(folder) / 'manifest.json'
            subprocess.run([sys.executable, '-B', '-m', 'cutrepo.runtime', str(manifest)],
                           cwd=store.root, check=True)
            meta, revision = json.loads(manifest.read_bytes())
        state = store.read()
        if revision != state[1]:
            raise scene.Conflict('打开期间工程已变更，请重新打开')
        return cls(meta, state, store=store)

    def __init__(self, meta, state=None, *, store=None):
        self.store = store or scene.Store()
        self.assets = Assets(self.store.root)
        self._data, self.revision = state or self.store.read()
        self._meta = meta
        self.timeline = Timeline(**meta['timeline'])
        self._index()

    def _register(self, key, kind, name, **info):
        if key in self.objects or not isinstance(key, str) or not key:
            raise ValueError(f'工程对象 ID 无效或重复 {key}')
        obj = self.objects[key] = Object(self, key, kind, name, **info)
        return obj

    @property
    def deliveries(self):
        return deepcopy(self._meta.get('deliveries', {}))

    @property
    def candidates(self):
        from .candidates import resolve
        edits = self._data.get('candidates', {})
        result = {}
        for key, spec in self._meta.get('candidates', {}).items():
            edit = edits.get(key, {})
            if edit and edit['basis'] != scene.digest(json.dumps(spec['shots'], sort_keys=True).encode()):
                result[key] = dict(resolve(spec, {}), stale=True)
            else:
                result[key] = resolve(spec, edit)
                if result[key]['shots'] != spec['shots']:
                    result[key]['original'] = spec['shots']
        return result

    def set_candidate(self, key, *, selected=None, shots=None):
        from .candidates import resolve
        base = self._meta['candidates'][key]
        current = self.candidates[key]
        rows = current['shots'] if shots is None else shots
        patch = dict(selected=current['selected'] if selected is None else selected,
                     basis=scene.digest(json.dumps(base['shots'], sort_keys=True).encode()),
                     shots=[{k:s[k] for k in ('id','start','end')} for s in rows])
        resolve(base, patch)
        self._data.setdefault('candidates', {})[key] = patch

    def candidate_sequence(self, key):
        from .candidates import sequence
        return sequence(self.store.root, self.candidates[key]['shots'])

    @property
    def settings_defaults(self):
        from .settings import Settings
        return Settings().updated(self._meta.get('settingsDefaults', {}))

    @property
    def settings(self):
        return self.settings_defaults.updated(self._data.get('settings', {}))

    @property
    def canvas(self):
        return self.settings.canvas

    @property
    def fps_locked(self):
        return bool(self.timeline.document() or self._data['images'] or
                    any({'start', 'end', 'in_point'} & set(v) for v in self._data['overrides'].values()))

    def configure(self, **changes):
        settings = self.settings.updated(changes)
        if settings.canvas.fps != self.timeline.fps and self.fps_locked:
            raise ValueError('已有切点或按帧保存的图层，请先迁移时间数据再修改帧率')
        defaults = self.settings_defaults.values()
        self._data['settings'] = {k:v for k,v in settings.values().items() if defaults[k] != v}

    def _index(self):
        self.objects, self.layers, self.audio, self.values = {}, [], [], {}
        self._tracks = {}
        for key in self.timeline.ids:
            obj = self._register(key, 'clip', key)
            obj.components['timing'] = Component(
                lambda k=key: self._clip(k),
                lambda field, value, k=key: self._trim(k, field, value))

        self._specs = {s['id']: s for s in self._meta['controls']}
        groups = {}
        for key, spec in self._specs.items():
            ref = spec['object']
            group = groups.setdefault(ref['id'], {})
            name = key.removeprefix(ref['id']+'.')
            if name in group:
                raise ValueError(f'重复的对象参数 {key}')
            group[name] = key
            ui.validate(spec, self._data['parameters'].get(key, spec['default']))
        for key, mapping in groups.items():
            ref = self._specs[next(iter(mapping.values()))]['object']
            obj = self._register(key, 'effect', ref['name'])
            obj.components['parameters'] = Component(
                lambda m=mapping: {k: self._data['parameters'].get(v, self._specs[v]['default'])
                                   for k, v in m.items()},
                lambda field, value, m=mapping: self.set_parameter(m[field], value))

        for item in self._data['images']:
            if (not re.fullmatch(r'png_[0-9a-f]{32}', item['id'])
                    or not (self.store.stickers / (item['id']+'.png')).is_file()):
                raise ValueError(f'贴图不存在 {item["id"]}')
        prototypes = {}
        for info in self._meta['layers'] + self._data['images'] + self._meta.get('audio', []):
            key = info['id']
            if key in prototypes:
                raise ValueError(f'重复图层 {key}')
            prototypes[key] = info
            if key not in self._data['removed']:
                self._track(info, key, info['name'])
        for key, ref in self._data['copies'].items():
            if ref['prototype'] not in prototypes:
                raise ValueError(f'{key} 缺少原型 {ref["prototype"]}，请恢复脚本定义')
            self._track(prototypes[ref['prototype']], key, ref['name'])

        self._index_groups()

    def _index_groups(self):
        self.groups = {}
        declarations = self._meta.get('objectGroups', {})
        extra = self._data.get('groups', {})
        if declarations.keys() & extra.keys():
            raise ValueError('编组 ID 与脚本重复')
        for key, spec in {**declarations, **extra}.items():
            members = [k for k in spec['members'] if k in self._tracks]
            if not members:
                continue
            obj = self._register(key, 'group', spec['name'])
            hidden = key in self._data.get('hiddenGroups', [])
            self.groups[key] = dict(name=obj.name, members=members, hidden=hidden,
                                    scripted=key in declarations)
            if any(k in members for k in (s['id'] for s in self.audio)):
                mix = self._data.get('mix', {}).get(key, {})
                volume = mix.get('volume', spec.get('volume', 1))
                muted = mix.get('muted', spec.get('muted', False))
                audio.validate_bus(volume, muted)
                self.groups[key].update(volume=volume, muted=muted)
                obj.components['audio'] = Component(
                    lambda k=key: {f: self.groups[k][f] for f in ('volume', 'muted')},
                    lambda field, value, k=key: self.mix_group(k, **{field: value}))
            for k in members:
                item = self._tracks[k]
                if 'parent' in item:
                    raise ValueError(f'{k} 已属于其他组')
                item.update(parent=key, groupHidden=hidden)

    def mix_group(self, key, *, volume=None, muted=None):
        group = self.groups[key]
        if 'volume' not in group:
            raise ValueError('组内没有独立音频')
        level = group['volume'] if volume is None else volume
        mute = group['muted'] if muted is None else muted
        audio.validate_bus(level, mute)
        self._data.setdefault('mix', {})[key] = dict(volume=level, muted=mute)
        self._index()

    def group(self, key, name, members):
        members = list(members)
        if (not isinstance(key, str) or not key.strip() or key in self.objects
                or key in self._meta.get('objectGroups', {}) or key in self._data.get('groups', {})
                or not isinstance(name, str) or not name.strip() or not members
                or len(set(members)) != len(members)
                or any(k not in self._tracks or 'parent' in self._tracks[k] for k in members)):
            raise ValueError('请使用唯一组名和未编组的图层或声音')
        self._data.setdefault('groups', {})[key] = dict(name=name, members=members)
        self._index()
        return self.objects[key]

    def ungroup(self, key):
        if self.groups[key]['scripted']:
            raise ValueError('请在脚本中解除此组')
        del self._data['groups'][key]
        self._data.get('mix', {}).pop(key, None)
        self._hide_group(key, False)
        self._index()

    def _hide_group(self, key, hidden):
        state = set(self._data.get('hiddenGroups', []))
        if hidden:
            state.add(key)
        else:
            state.discard(key)
        self._data['hiddenGroups'] = sorted(state)

    def transform_group(self, key, *, dx=0, dy=0, scale=1, frames=0, hidden=None):
        """Apply a single edit to the children, preserving individual adjustments."""
        members = self.groups[key]['members']
        if (type(frames) is not int or (hidden is not None and type(hidden) is not bool)
                or not all(type(v) in (int, float) and abs(v) <= 1e8 for v in (dx, dy, scale))
                or scale <= 0):
            raise ValueError('组变换参数无效')
        if any(self.values[k]['locked'] for k in members):
            raise ValueError('请先解锁组内成员')
        clocks = {(t['anchor'], t.get('clipId')) for t in map(self._tracks.get, members)}
        if frames and len(clocks) != 1:
            raise ValueError('不同时钟不能一起移动时间')
        visuals = [self.values[k] for k in members if 'x' in self.values[k]]
        if visuals:
            cx, cy = (sum(v[axis] for v in visuals) / len(visuals) for axis in ('x', 'y'))
        changes = {}
        for k in members:
            v = self.values[k]
            patch = {}
            if frames:
                patch.update(start=v['start'] + frames, end=v['end'] + frames)
            if 'x' in v and (dx or dy or scale != 1):
                patch.update(x=cx + (v['x']-cx)*scale + dx, y=cy + (v['y']-cy)*scale + dy,
                             scale=v['scale']*scale)
            if patch:
                self._check(self._tracks[k], dict(v, **patch))
                changes[k] = patch
        for k, patch in changes.items():
            self.update(k, **patch)
        if hidden is not None:
            self._hide_group(key, hidden)
            self._index()

    def _copy_group(self, key, members):
        clone = 'group_' + uuid.uuid4().hex
        original = self.groups[key]
        self._data.setdefault('groups', {})[clone] = dict(
            name=original['name'] + ' · 副本', members=members)
        if 'volume' in original:
            self._data.setdefault('mix', {})[clone] = dict(volume=original['volume'], muted=original['muted'])
        self._hide_group(clone, original['hidden'])
        return clone

    def sources(self, key, *, cue=None, text=None):
        """Resolve a saved instance, not the browser's path or an unsaved draft."""
        if text is not None:
            if cue is not None:
                raise ValueError('请只指定一个源码 ID')
            cue = text
        obj = self.objects[key]
        refs = {}

        def add(role, ref):
            if ref and ref not in refs.values():
                refs[role] = ref

        def stored(role, section, *keys):
            path = self.store.file
            if path.exists():
                ref = locations.json_field(path, (section, *keys))
            else:
                name = 'layers.json' if section == 'overrides' else 'parameters.json'
                ref = locations.json_field(self.store.root / name, keys)
            add(role, ref)

        if obj.kind in ('layer', 'audio'):
            item = self._tracks[key]
            patch = self._data['overrides'].get(key, {})
            if cue is not None and obj.kind == 'layer':
                fields = item['media']['fields']
                field = next(f for f in fields.values() if f['key'] == cue)
                if cue in patch.get('texts', {}):
                    stored('覆盖', 'overrides', key, 'texts', cue)
                add('原文' if refs else '内容', field.get('content'))
                add('渲染器', field.get('renderer'))
            add('定义', item.get('definition'))
            add('动画', item.get('motionSource'))
            if patch and '覆盖' not in refs:
                stored('属性', 'overrides', key)
        if obj.kind == 'effect':
            for spec in self._specs.values():
                if spec['object']['id'] != key:
                    continue
                name = spec['id']
                if name in self._data['parameters']:
                    stored(f'覆盖 · {name}', 'parameters', name)
                if spec['kind'] == 'source':
                    add(f'源码 · {name}', spec.get('definition'))
                add('定义', spec['object'].get('definition') or spec.get('definition'))
        return refs

    def _track(self, info, key, name):
        item = dict(info, prototype=info['id'], id=key, name=name)
        ref = self._data['copies'].get(key, {})
        if 'clipId' in ref:
            item.update(anchor='clip', clipId=ref['clipId'], clipOffset=ref['clipOffset'])
        self._tracks[key] = item
        sound = item.get('kind') == 'audio'
        obj = self._register(key, 'audio' if sound else 'layer', name,
                             prototype=item['prototype'], anchor=item['anchor'],
                             script=item['component']['name'] if item.get('component') else None)
        patch = scene.decode_layer(self._data['overrides'].get(key, {}))
        if sound:
            self.audio.append(item)
            style = {**info['defaults'], **patch}
            groups = dict(audio=audio.FIELDS)
        else:
            self.layers.append(item)
            style = layers.resolve(info['defaults'], patch)
            groups = dict(transform=('x', 'y', 'rotation', 'scale'),
                          appearance=('opacity', 'visible', 'locked', 'z'))
        self._check(item, style)
        self.values[key] = style
        groups['timing'] = ('start', 'end', 'in_point') if item.get('media') else ('start', 'end')
        for group, fields in groups.items():
            obj.components[group] = Component(
                lambda fields=fields: {k: self.values[key][k] for k in fields},
                lambda field, value: self.update(key, **{field: value}))
        if 'sources' in style:
            obj.components['sources'] = Component(
                lambda: self.values[key]['sources'],
                lambda field, value: self.update(key, sources={**self.values[key]['sources'], field: value}))
        if item.get('component'):
            obj.components['motion'] = Component(
                lambda: self.values[key]['params'],
                lambda field, value: self.update(key, params={**self.values[key]['params'], field: value}))

    @staticmethod
    def _check(item, style):
        if item.get('kind') == 'audio':
            return audio.validate(item, style)
        layers.validate(style)
        if 'sources' in style:
            if style['sources'].keys() != item['defaults'].get('sources', {}).keys() or not style['sources']:
                raise ValueError('源码 ID 与脚本不匹配')
            for field in item['media']['fields'].values():
                ui.validate_source(style['sources'][field['key']], field.get('language'))
        media = item.get('media')
        if media:
            if not media['first'] <= style['in_point'] <= media['stop'] - (style['end']-style['start']):
                raise ValueError('图层超出素材片段')
        elif 'in_point' in style:
            raise ValueError('静态图层没有素材入帧')
        if item.get('component'):
            ui.validate_all(item['component']['fields'], style.get('params'))
        elif 'params' in style:
            raise ValueError('图层未声明动画参数')

    def update(self, key, **changes):
        if key not in self.values:
            raise KeyError(key)
        item = self._tracks[key]
        old = self.values[key]
        changes = scene.decode_layer(changes)
        # Trim the head without changing the displayed source frame at the playhead.
        # Moving both endpoints translates the clip and leaves the media offset intact.
        if (item.get('media') and not item['media'].get('still')
                and 'start' in changes and 'end' not in changes and 'in_point' not in changes):
            if type(changes['start']) is not int:
                raise ValueError('入帧须为整数')
            changes['in_point'] = old['in_point'] + changes['start'] - old['start']
        style = dict(old, **changes)
        self._check(item, style)
        self.values[key] = style
        if item.get('kind') == 'audio':
            patch = {k: v for k, v in style.items() if item['defaults'][k] != v}
        else:
            patch = layers.overrides(item['defaults'], style)
        if patch:
            self._data['overrides'][key] = scene.encode_layer(patch)
        else:
            self._data['overrides'].pop(key, None)

    def move(self, key, start):
        """Move an entire overlay or sound to an anchor frame, preserving its trim."""
        if type(start) is not int:
            raise ValueError('入帧须为整数')
        values = self.values[key]
        self.update(key, start=start, end=start + values['end'] - values['start'])

    def reset(self, key):
        if key in self.values:
            self._data['overrides'].pop(key, None)
            self._index()
        elif self.objects[key].kind == 'effect':
            for spec in self._specs.values():
                if spec['object']['id'] == key:
                    self.set_parameter(spec['id'], spec['default'])
        else:
            raise ValueError('请用 edit("reset") 恢复完整主轨')

    def set_parameter(self, key, value):
        spec = self._specs[key]
        ui.validate(spec, value)
        if value == spec['default']:
            self._data['parameters'].pop(key, None)
        else:
            self._data['parameters'][key] = value

    def _clip(self, key):
        i = self.timeline.ids.index(key)
        a, b = self.timeline.segments[i]
        return dict(start=self.timeline.offsets[i], in_point=a, out_point=b, duration=b-a)

    def _trim(self, key, field, value):
        if field not in ('in_point', 'out_point'):
            raise AttributeError('主轨起点和时长由顺序与入出帧决定')
        cut = self._clip(key)
        cut[field] = value
        self.edit('trim', id=key, start=cut['in_point'], end=cut['out_point'])

    def edit(self, op, **kwargs):
        edit, focus = self.timeline.edit(op, **kwargs)
        self.set_timeline(edit)
        return self.objects[focus]

    def set_timeline(self, edit):
        if (edit.fps, edit.frames) != (self.timeline.fps, self.timeline.frames):
            raise ValueError('时间基准不匹配')
        edit = Timeline.from_data(edit.data(), self.timeline.shots)
        self.timeline = edit
        self._data['timeline'] = edit.document()
        self._index()

    def add_image(self, raw, name, anchor='output', start=0):
        item = layers.import_png(raw, name, anchor, start,
                                 dict(self._meta, timeline=self.timeline.data()), self.store.stickers)
        item['defaults']['z'] = max((self.values[i['id']]['z'] for i in self.layers), default=0) + 1
        self._data['images'].append(item)
        self._index()
        return self.objects[item['id']]

    def attachments(self, key, pending=None):
        """Map tracks to offsets on a fresh copy. Drafts can copy earlier drafts."""
        edit = self.timeline
        i = edit.ids.index(key)
        start = edit.segments[i][0]
        tracks = {}
        for item in self._tracks.values():
            if item['anchor'] == 'clip':
                base = edit.local_zero(i, item)
                if base is not None:
                    tracks[item['id']] = base - start
        for parent, offset in edit.bindings[i].items():
            for track, shift in (pending or {}).get(parent, {}).items():
                tracks[track] = offset + shift - start
        return tracks

    def copy_attachments(self, pending):
        """Materialize only copies surviving the entire sequence transaction."""
        surviving = {k for row in self.timeline.bindings for k in row}
        for target, tracks in pending.items():
            if target not in surviving:
                continue
            attached = {}
            for key, offset in tracks.items():
                item = self._tracks[key]
                if (item['anchor'] != 'clip' or type(offset) is not int
                        or abs(offset) > max([self.timeline.frames] + [s.get('available', 0) for s in self.timeline.shots])):
                    raise ValueError('副本绑定无效')
                copied = self._copy_track(key, clipId=target, clipOffset=offset)
                if 'parent' in item:
                    attached.setdefault(item['parent'], []).append(copied)
            for parent, members in attached.items():
                self._copy_group(parent, members)
        self._index()

    def duplicate(self, key, *, with_attached=False):
        obj = self.objects[key]
        if obj.kind == 'clip':
            tracks = self.attachments(key) if with_attached else {}
            clone = self.edit('duplicate', id=key)
            if tracks:
                self.copy_attachments({clone.id: tracks})
            return self.objects[clone.id]
        if with_attached:
            raise ValueError('只有主轨片段可连同绑定对象复制')
        if obj.kind == 'group':
            clone = self._copy_group(key, [self._copy_track(k) for k in self.groups[key]['members']])
        else:
            clone = self._copy_track(key)
        self._index()
        return self.objects[clone]

    def _copy_track(self, key, **binding):
        obj = self.objects[key]
        if obj.kind not in ('layer', 'audio'):
            raise ValueError('build() 中的全局效果没有独立的渲染实例')
        clone = obj.kind + '_' + uuid.uuid4().hex
        self._data['copies'][clone] = dict(prototype=obj.prototype, name=obj.name + ' · 副本')
        item = self._tracks[key]
        if item['anchor'] == 'clip':
            self._data['copies'][clone].update(binding or dict(
                clipId=item['clipId'], clipOffset=item.get('clipOffset', 0)))
        if key in self._data['overrides']:
            self._data['overrides'][clone] = deepcopy(self._data['overrides'][key])
        return clone

    def delete(self, key):
        obj = self.objects[key]
        if obj.kind == 'clip':
            return self.edit('delete', id=key)
        if obj.kind not in ('layer', 'audio'):
            raise ValueError('请在脚本中移除全局效果')
        if key in self._data['copies']:
            del self._data['copies'][key]
        else:
            self._data['removed'].append(key)
        self._data['overrides'].pop(key, None)
        # Keep a deleted prototype while any copy references its PNG.
        removed = self._data['removed']
        for image in self._data['images'].copy():
            if image['id'] in removed and not any(
                    c['prototype'] == image['id'] for c in self._data['copies'].values()):
                self._data['images'].remove(image)
                removed.remove(image['id'])
        self._index()

    def restore(self, key):
        self._data['removed'].remove(key)
        self._index()
        return self.objects[key]

    def save(self):
        if ('settingsDefaults' in self._meta and self.fps_locked
                and self.settings.canvas.fps != self.timeline.fps):
            raise ValueError('修改帧率后请保存并重新打开工程，再按帧编辑')
        self._data['timeline'] = self.timeline.document()
        self.revision = self.store.save(self._data, self.revision)
        return self.revision
