#!/usr/bin/env python3
"""
MIDI zu MOD Konverter
Konvertiert MIDI-Dateien in MOD-Format mit PSG-Unterstützung (TI SN76489)
"""

import argparse
import struct
import mido
import math
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from collections import defaultdict

@dataclass
class ModSample:
    name: str
    length: int
    finetune: int
    volume: int
    repeat_start: int
    repeat_length: int
    data: bytes

@dataclass
class ModNote:
    sample: int
    period: int
    effect: int
    effect_param: int

class PSGGenerator:
    """Generiert PSG-ähnliche Samples für den TI SN76489"""
    
    SAMPLE_RATE = 8363  # Standard MOD Sample Rate
    
    @staticmethod
    def generate_square_wave(frequency: float, duration: float, duty_cycle: float = 0.5) -> bytes:
        """Generiert eine Rechteckwelle"""
        samples = int(PSGGenerator.SAMPLE_RATE * duration)
        data = bytearray()
        
        for i in range(samples):
            t = i / PSGGenerator.SAMPLE_RATE
            phase = (t * frequency) % 1.0
            amplitude = 127 if phase < duty_cycle else -128
            data.append(amplitude & 0xFF)
        
        return bytes(data)
    
    @staticmethod
    def generate_noise() -> bytes:
        """Generiert ein Rausch-Sample für Percussion"""
        import random
        samples = 1000
        data = bytearray()
        
        for _ in range(samples):
            amplitude = random.randint(-128, 127)
            data.append(amplitude & 0xFF)
        
        return bytes(data)

class MidiToModConverter:
    def __init__(self):
        self.mod_samples: List[ModSample] = []
        self.pattern_data: List[List[List[ModNote]]] = []
        self.song_positions: List[int] = []
        self.title = "MIDI2MOD"
        self.num_channels = 4  # Standard für MOD
        self.restart_position = 0
        self.initial_speed = 6  # MOD Speed (Ticks per Row)
        self.initial_bpm = 125  # MOD BPM
        
        # MIDI Note zu MOD Period Conversion Table (Amiga Periods)
        self.note_periods = self._generate_period_table()
        
        # PSG Channel Mapping
        self.psg_channels = {
            0: "Square 1",
            1: "Square 2", 
            2: "Square 3",
            3: "Noise"
        }
        
    def _generate_period_table(self) -> Dict[int, int]:
        """Generiert die Periode-Tabelle für MIDI-Noten"""
        periods = {}
        # C-3 = Note 60 in MIDI, Period 428 in MOD
        base_period = 428
        base_note = 60
        
        for note in range(128):
            # Berechne Period basierend auf Halbton-Abstand
            semitone_diff = note - base_note
            period = int(base_period * (2 ** (-semitone_diff / 12)))
            periods[note] = max(113, min(856, period))  # MOD Period Limits
        
        return periods
    
    def _create_psg_samples(self):
        """Erstellt PSG-ähnliche Samples"""
        # Square Wave Samples für verschiedene Tonhöhen
        for i, channel_name in self.psg_channels.items():
            if i < 3:  # Square Wave Kanäle
                sample_data = PSGGenerator.generate_square_wave(440.0, 0.5)
                sample = ModSample(
                    name=f"{channel_name:22s}",  # MOD Sample Namen sind 22 Zeichen
                    length=len(sample_data),
                    finetune=0,
                    volume=64,
                    repeat_start=0,
                    repeat_length=len(sample_data),
                    data=sample_data
                )
            else:  # Noise Kanal
                sample_data = PSGGenerator.generate_noise()
                sample = ModSample(
                    name=f"{channel_name:22s}",
                    length=len(sample_data),
                    finetune=0,
                    volume=64,
                    repeat_start=0,
                    repeat_length=len(sample_data),
                    data=sample_data
                )
            
            self.mod_samples.append(sample)
        
        # Fülle auf 31 Samples auf (MOD Standard)
        while len(self.mod_samples) < 31:
            empty_sample = ModSample(
                name=" " * 22,
                length=0,
                finetune=0,
                volume=0,
                repeat_start=0,
                repeat_length=1,
                data=b""
            )
            self.mod_samples.append(empty_sample)
    
    def _midi_to_patterns(self, midi_file, tempo_scale: float = 1.0) -> None:
        """Konvertiert MIDI-Tracks zu MOD-Patterns"""
        # Sammle alle MIDI-Events mit Tempo-Information
        events = []
        tempo_events = []
        
        for track in midi_file.tracks:
            time = 0
            for msg in track:
                time += msg.time
                if hasattr(msg, 'note') and msg.type in ['note_on', 'note_off']:
                    events.append((time, msg))
                elif msg.type == 'set_tempo':
                    tempo_events.append((time, msg.tempo))
        
        # Standard-Tempo falls keines definiert
        if not tempo_events:
            tempo_events.append((0, 500000))  # 120 BPM
        
        # Sortiere Events nach Zeit
        events.sort(key=lambda x: x[0])
        tempo_events.sort(key=lambda x: x[0])
        
        if not events:
            return
        
        # Berechne MOD-Timing
        ticks_per_beat = midi_file.ticks_per_beat
        
        # MOD verwendet 6 Ticks pro Row bei Standard-Tempo
        # Bei 125 BPM und 6 Ticks/Row = 50 Hz Update Rate
        mod_speed = 6  # Standard MOD Speed
        mod_bpm = 125  # Standard MOD BPM
        
        # Berechne wie viele MIDI-Ticks pro MOD-Row
        current_tempo = tempo_events[0][1]  # Microseconds per beat
        bpm = 60000000 / current_tempo
        
        # Verhältnis von MIDI zu MOD Timing (mit Tempo-Skalierung)
        midi_ticks_per_mod_row = (ticks_per_beat / (4 * mod_speed / 6)) * tempo_scale
        
        print(f"MIDI BPM: {bpm:.1f}, MIDI Ticks/Beat: {ticks_per_beat}")
        print(f"MOD Speed: {mod_speed}, MOD BPM: {mod_bpm}")
        print(f"MIDI Ticks pro MOD Row: {midi_ticks_per_mod_row:.2f}")
        
        # Bestimme Gesamtlänge in MOD-Rows
        if events:
            total_midi_ticks = max(event[0] for event in events)
            total_mod_rows = int(total_midi_ticks / midi_ticks_per_mod_row) + 1
            
            print(f"Gesamtlänge: {total_midi_ticks} MIDI Ticks = {total_mod_rows} MOD Rows")
        else:
            total_mod_rows = 64
        
        # Erstelle Patterns (64 Rows pro Pattern)
        rows_per_pattern = 64
        num_patterns = (total_mod_rows + rows_per_pattern - 1) // rows_per_pattern
        
        print(f"Erstelle {num_patterns} Pattern(s)")
        
        # Initialisiere Patterns
        for pattern_idx in range(num_patterns):
            pattern = [[ModNote(0, 0, 0, 0) for _ in range(self.num_channels)] 
                      for _ in range(rows_per_pattern)]
            self.pattern_data.append(pattern)
        
        # Pattern-Reihenfolge
        self.song_positions = list(range(num_patterns))
        
        active_notes = {}  # Track welche Noten aktiv sind
        channel_assignment = {}  # MIDI-Kanal zu MOD-Kanal Zuordnung
        next_free_channel = 0
        
        for time_ticks, msg in events:
            # Berechne MOD-Position
            mod_row = int(time_ticks / midi_ticks_per_mod_row)
            pattern_idx = mod_row // rows_per_pattern
            row_in_pattern = mod_row % rows_per_pattern
            
            if pattern_idx >= len(self.pattern_data):
                continue
            
            if msg.type == 'note_on' and msg.velocity > 0:
                # Weise MIDI-Kanal einem MOD-Kanal zu (Round-Robin)
                if msg.channel not in channel_assignment:
                    channel_assignment[msg.channel] = next_free_channel % self.num_channels
                    next_free_channel += 1
                
                mod_channel = channel_assignment[msg.channel]
                
                # Bestimme Sample basierend auf Kanal
                sample_num = (mod_channel % 3) + 1  # Samples 1-3 für Square, 4 für Noise
                if mod_channel == 3:  # Noise channel
                    sample_num = 4
                
                # Konvertiere MIDI-Note zu MOD-Period
                period = self.note_periods.get(msg.note, 428)
                
                # Volume-Effekt basierend auf Velocity
                volume = int((msg.velocity / 127.0) * 64)
                effect = 0xC  # Set Volume
                effect_param = volume
                
                note = ModNote(
                    sample=sample_num,
                    period=period,
                    effect=effect,
                    effect_param=effect_param
                )
                
                self.pattern_data[pattern_idx][row_in_pattern][mod_channel] = note
                active_notes[(msg.channel, msg.note)] = (pattern_idx, row_in_pattern, mod_channel)
            
            elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
                # Note Off - Volume auf 0 setzen
                key = (msg.channel, msg.note)
                if key in active_notes:
                    old_pattern, old_row, old_channel = active_notes[key]
                    
                    # Cut-Effekt hinzufügen wenn möglich
                    if (pattern_idx < len(self.pattern_data) and 
                        row_in_pattern < rows_per_pattern):
                        
                        current_note = self.pattern_data[pattern_idx][row_in_pattern][old_channel]
                        if current_note.sample == 0:  # Leere Note
                            note_off = ModNote(
                                sample=0,
                                period=0,
                                effect=0xC,  # Set Volume
                                effect_param=0  # Volume 0
                            )
                            self.pattern_data[pattern_idx][row_in_pattern][old_channel] = note_off
                    
                    del active_notes[key]
        
        # Setze MOD-Timing-Parameter
        self.initial_speed = mod_speed
        self.initial_bpm = mod_bpm
    
    def convert(self, midi_path: str, output_path: str, tempo_scale: float = 1.0) -> None:
        """Hauptkonvertierungsfunktion"""
        try:
            # Lade MIDI-Datei
            midi_file = mido.MidiFile(midi_path)
            print(f"Lade MIDI-Datei: {midi_path}")
            print(f"Tracks: {len(midi_file.tracks)}")
            print(f"Ticks per beat: {midi_file.ticks_per_beat}")
            
            # Erstelle PSG-Samples
            self._create_psg_samples()
            
            # Konvertiere MIDI zu Patterns mit Tempo-Skalierung
            self._midi_to_patterns(midi_file, tempo_scale)
            
            # Schreibe MOD-Datei
            self._write_mod_file(output_path)
            
            print(f"Konvertierung abgeschlossen: {output_path}")
            print(f"Patterns erstellt: {len(self.pattern_data)}")
            print(f"Song-Länge: {len(self.song_positions)} Positionen")
            
        except Exception as e:
            print(f"Fehler bei der Konvertierung: {e}")
            raise
    
    def _write_mod_file(self, output_path: str) -> None:
        """Schreibt die MOD-Datei"""
        with open(output_path, 'wb') as f:
            # MOD Header
            title = self.title.encode('ascii')[:20].ljust(20, b'\x00')
            f.write(title)
            
            # Sample Headers
            for sample in self.mod_samples:
                name = sample.name.encode('ascii')[:22].ljust(22, b'\x00')
                f.write(name)
                f.write(struct.pack('>H', sample.length // 2))  # Length in words
                f.write(struct.pack('B', sample.finetune & 0x0F))
                f.write(struct.pack('B', sample.volume))
                f.write(struct.pack('>H', sample.repeat_start // 2))
                f.write(struct.pack('>H', sample.repeat_length // 2))
            
            # Song data
            f.write(struct.pack('B', len(self.song_positions)))
            f.write(struct.pack('B', self.restart_position))
            
            # Pattern order table
            pattern_order = self.song_positions + [0] * (128 - len(self.song_positions))
            f.write(struct.pack('128B', *pattern_order))
            
            # Format identifier
            f.write(b'M.K.')
            
            # Pattern data
            for pattern in self.pattern_data:
                for row in pattern:
                    for note in row:
                        # MOD Note Format (4 bytes pro Note)
                        byte1 = (note.sample & 0xF0) | ((note.period >> 8) & 0x0F)
                        byte2 = note.period & 0xFF
                        byte3 = ((note.sample & 0x0F) << 4) | (note.effect & 0x0F)
                        byte4 = note.effect_param & 0xFF
                        
                        f.write(struct.pack('BBBB', byte1, byte2, byte3, byte4))
            
            # Füge Speed/BPM-Commands zum ersten Pattern hinzu wenn nötig
            if self.pattern_data and self.initial_speed != 6:
                # Überschreibe erste Note mit Speed-Command
                first_pattern = self.pattern_data[0]
                if first_pattern:
                    speed_note = ModNote(0, 0, 0x0F, self.initial_speed)
                    first_pattern[0][0] = speed_note
            
            # Sample data
            for sample in self.mod_samples:
                if sample.data:
                    # Konvertiere zu signed 8-bit und schreibe
                    sample_data = sample.data
                    if len(sample_data) % 2:  # Pad to even length
                        sample_data += b'\x00'
                    f.write(sample_data)

def main():
    parser = argparse.ArgumentParser(
        description='Konvertiert MIDI-Dateien zu MOD-Format mit PSG-Unterstützung'
    )
    parser.add_argument(
        'input', 
        help='Eingabe MIDI-Datei'
    )
    parser.add_argument(
        'output', 
        help='Ausgabe MOD-Datei'
    )
    parser.add_argument(
        '--psg-type', 
        choices=['sn76489'], 
        default='sn76489',
        help='PSG-Typ (Standard: sn76489)'
    )
    parser.add_argument(
        '--channels', 
        type=int, 
        default=4,
        help='Anzahl der MOD-Kanäle (Standard: 4)'
    )
    parser.add_argument(
        '--tempo-scale', 
        type=float, 
        default=1.0,
        help='Tempo-Skalierungsfaktor (Standard: 1.0)'
    )
    parser.add_argument(
        '--mod-speed', 
        type=int, 
        default=6,
        help='MOD Speed (Ticks pro Row, Standard: 6)'
    )
    parser.add_argument(
        '--mod-bpm', 
        type=int, 
        default=125,
        help='MOD BPM (Standard: 125)'
    )
    parser.add_argument(
        '--verbose', '-v', 
        action='store_true',
        help='Ausführliche Ausgabe'
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        print(f"Eingabe: {args.input}")
        print(f"Ausgabe: {args.output}")
        print(f"PSG-Typ: {args.psg_type}")
        print(f"Kanäle: {args.channels}")
        print(f"Tempo-Skalierung: {args.tempo_scale}")
        print(f"MOD Speed: {args.mod_speed}")
        print(f"MOD BPM: {args.mod_bpm}")
    
    try:
        converter = MidiToModConverter()
        converter.num_channels = args.channels
        converter.initial_speed = args.mod_speed
        converter.initial_bpm = args.mod_bpm
        converter.convert(args.input, args.output, args.tempo_scale)
        
    except FileNotFoundError:
        print(f"Fehler: Datei '{args.input}' nicht gefunden")
        return 1
    except Exception as e:
        print(f"Konvertierungsfehler: {e}")
        return 1
    
    return 0

if __name__ == '__main__':
    exit(main())