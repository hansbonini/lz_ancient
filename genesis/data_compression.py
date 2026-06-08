import struct
import sys
from romhacking.common import BitArray, RingBuffer, Compression, LZSS


class LZANCIENT(LZSS):
    """
        Class to manipulate LZANCIENT Compression

        Games where this compression is found:
            - [SMD] Beyond Oasis
            - [SMD] Streets of Rage 2
    """

    signature = b'\x02\x00\x00\x60\xE7\x18\x06\x40\x00\x03\x02\x01\x00\x1F'

    def __init__(self, input_data):
        super(LZANCIENT, self).__init__(input_data)

    def bitclear(self, value=0x0, index=0):
        if (value >> index) & 0x1:
            return value ^ (1 << index)
        return value

    def rotate_bits_left(self, value=0x0, bits_to_rotate=0, max_bits=8):
        return (value << bits_to_rotate % max_bits) & (2**max_bits-1) | ((value & (2**max_bits-1)) >> (max_bits-(bits_to_rotate % max_bits)))

    def decompress(self, offset=0):
        self._output = bytearray()
        self.DATA.ENDIAN = ">"
        print('input offset is 0x%08x'%offset)
        self.DATA.set_offset(offset+2)
        offset2 = self.DATA.get_offset()
        print('input DATA offset is 0x%08x'%(self.DATA.get_offset()))
        if self.DATA.read_8() == 0x0:
            pass
        else:
            self.DATA.set_offset(offset)
            # low, high = self.DATA.read_8(), self.DATA.read_8()
            # to little endian
            # compressed_size = ((high << 8) | low)
            decompressed_size = 0x400
            # decompressed_size = 0x2C0
            while (len(self._output) < decompressed_size):
                ctrl = self.DATA.read_8()
                if not self.bitclear(ctrl, 7) == ctrl:
                    # LZ From buffer
                    ctrl = self.bitclear(ctrl, 7)
                    repeats = ((ctrl >> 2) & 0x1F) + 2
                    _readed = self.DATA.read_8()
                    position = (((ctrl & 0x3) << 8) | _readed) + 1
                    print('control is 0x%02x, readed is 0x%02x, output len is %d and position is %d'%(ctrl, _readed, len(self._output),position))
                    for i in range(repeats):
                        self._output.append(
                            self._output[len(self._output)-position])
                        print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))

                elif not self.bitclear(ctrl, 5) == ctrl:
                    if not self.bitclear(ctrl, 6) == ctrl:
                        repeats = (ctrl & 0x1F) + 2
                        _readed = self.DATA.read_8()
                        for i in range(repeats):
                            self._output.append(_readed)
                            print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
                            _next_readed = self.DATA.read_8()
                            self._output.append(_next_readed)
                            print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
                    else:
                        repeats = (ctrl & 0x1F) + 2
                        _readed = self.DATA.read_8()
                        for i in range(repeats):
                            self._output.append(_readed)
                            print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
                elif not self.bitclear(ctrl, 6) == ctrl:
                    repeats = (ctrl & 0x1F) + 2
                    _readed_high = self.DATA.read_8()
                    _readed_low = self.DATA.read_8()
                    for i in range(repeats):
                        self._output.append(_readed_high)
                        print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
                        self._output.append(_readed_low)
                        print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
                else:
                    # RAW
                    length = (ctrl & 0x1F) + 1
                    for i in range(length):
                        self._output.append(self.DATA.read_8())
                        print('Byte[%d]: 0x%02x'%(len(self._output)-1,self._output[len(self._output)-1]))
        print('input DATA offset is 0x%08x'%(self.DATA.get_offset()))
        return self._output

    def compress(self):
        self.DATA.ENDIAN = '<'
        self._window = RingBuffer(0x2000, 0x00, 0x00)
        self._input = bytearray(self.DATA.read())
        self._output = bytearray()
        #self._output.append(0x0)
        #self._output.append(0x0)
        self._encoded = 0
        self.LOOKAHEAD = 0b1111
        while self._encoded < self.DATA.SIZE:
            print('self._encoded is %d, DATA.SIZE is %d'%(self._encoded, self.DATA.SIZE))
            # Search for RLE match
            rle_match = self.find_best_rle_match()
            # Search for RLE word match
            rle_match_word = self.find_word_best_rle_match()
            # Search for RLE interleave match
            rle_match_interleave = self.find_interleave_best_rle_match()
            # Search for LZ matches
            lz_match = self.find_best_lz_match()
            print('rle_match is %d, rle_match_word is %d, rle_match_interleave is %d, lz_match[0] is %d'%(rle_match, rle_match_word, rle_match_interleave, lz_match[0]))
            # LZ
            if (lz_match[0] >= 2) and ((lz_match[0] >= rle_match_interleave) or (rle_match_interleave >= 6)) and (lz_match[0] >= rle_match) and (lz_match[0] > rle_match_word):
                if self._window.CURSOR > 0:
                    self.flush_window()
                self.DATA.CURSOR += lz_match[0]
                self._encoded += lz_match[0]
                lz_length, lz_offset = lz_match
                lz_length -= 2
                lz_offset -= 1
                self._output.append(0x80 | ((lz_length & 0x1F) << 2) |
                                    ((lz_offset >> 8) & 0x3))
                self._output.append(lz_offset & 0xFF)
            # RLE
            elif (rle_match >= 2) and (rle_match >= (rle_match_word * 2) and (rle_match >= rle_match_interleave)):
                if self._window.CURSOR > 0:
                    self.flush_window()
                for i in range(rle_match):
                    _readed = self.DATA.read_8()
                self._encoded += rle_match
                rle_match -= 2
                self._output.append(0x20 | (rle_match & 0x1F))
                self._output.append(_readed)
            elif rle_match_interleave >= 2 and (rle_match_interleave > rle_match_word):
                if self._window.CURSOR > 0:
                    self.flush_window()
                self._output.append(0x60 | ((rle_match_interleave - 2) & 0x1F))
 
                for i in range(rle_match_interleave):
                    _readed = self.DATA.read_8()
                    if i == 0:
                        self._output.append(_readed)
                    _readed_repeat = self.DATA.read_8()
                    self._output.append(_readed_repeat)
                self._encoded += rle_match_interleave*2
            elif rle_match_word >= 2:
                if self._window.CURSOR > 0:
                    self.flush_window()
                for i in range(rle_match_word):
                    _readed_high = self.DATA.read_8()
                    _readed_low = self.DATA.read_8()
                self._output.append(0x40 | ((rle_match_word - 2) & 0x1F))
                self._output.append(_readed_high)
                self._output.append(_readed_low)
                self._encoded += rle_match_word*2
            # RAW
            else:
                _readed = self.DATA.read_8()
                self._window.append(_readed)
                if self._window.CURSOR > 0x1FFF:
                    self.flush_window()
                self._encoded += 1
        if self._window.CURSOR > 0:
            self.flush_window()
        #self._output[0] = len(self._output) & 0xFF
        #self._output[1] = len(self._output) >> 8
        #self._output.append(0x0)
        return self._output

    def find_best_rle_match(self):
        best_match = 0
        for i in range(min(34, self.DATA.SIZE-self._encoded)):
            if self._input[self._encoded] != self._input[self._encoded+i]:
                break
            best_match = i+1
        return best_match

    def find_word_best_rle_match(self):
        best_match = 0
        for i in range(min(34, ((self.DATA.SIZE-self._encoded) >> 1))):
            if (self._input[self._encoded] != self._input[self._encoded+(i*2)]) or (self._input[self._encoded+1] != self._input[self._encoded+1+(i*2)]):
                break
            best_match = i+1
        return best_match

    def find_interleave_best_rle_match(self):
        best_match = 0
        for i in range(min(34, ((self.DATA.SIZE-self._encoded) >> 1))):
            if (self._input[self._encoded] != self._input[self._encoded+(i*2)]):
                break
            best_match = i+1
        return best_match

    def find_best_lz_match(self):
        best_match_length = 0
        best_match_offset = 0

        if (self._encoded < 1):
            return (best_match_length, best_match_offset)

        for i in range(1, min(0x400, (self._encoded+1))):
            for length in range(min(self.DATA.SIZE-self._encoded, 34)):
                if self._input[self._encoded + length] != self._input[self._encoded - i + length]:
                    break
                if length == i:
                    break
                if (length+1) >= best_match_length:
                    best_match_length = length+1
                    best_match_offset = i
        return (best_match_length, best_match_offset)

    def flush_window(self):
        self._output.append(((self._window.CURSOR - 1) & 0x1F))
        for i in range(0, self._window.CURSOR):
            self._output.append(self._window._buffer[i])
        self._window.byte_fill(self._window.BYTE_FILL)
        self._window.CURSOR = 0
