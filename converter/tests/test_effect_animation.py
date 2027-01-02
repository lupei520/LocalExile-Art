import struct
import unittest

from vfxbridge.effect_animation import parse,sample


def fixture():
    identity=[1 if i%5==0 else 0 for i in range(16)]
    track=struct.pack('<BI6I',0,0,0,0,0,0,0,2)+struct.pack('<8f',0,0,0,1,30,0,0,.25)
    bundle=struct.pack('<3I',len(track),len(track),52)+struct.pack('<2I2Q2I4II',0,0,0,0,1,len(track),0,0,0,0,len(track))+track
    bone=struct.pack('<2B16f2B',255,255,*identity,4,0)+b'root'
    clip=struct.pack('<5B2I',1,0,30,ord('o'),3,0,len(track))+b'hit'
    return struct.pack('<3BIB',8,1,0,1,0)+bone+clip+bundle


class EffectAnimationTests(unittest.TestCase):
    def test_auxiliary_stream_is_retained_with_its_native_frame_clock(self):
        data=parse(fixture(),lambda block,size:block)
        self.assertEqual(data['bones'][0]['parent'],-1)
        clip,=data['clips'];self.assertEqual(clip['fps'],30)
        self.assertEqual(clip['frames'],30)
        self.assertEqual(sample(clip['tracks'][0]['streams'][5],15,(1,1,1)),(0.,0.,.625))

    def test_wrong_decoder_length_and_truncated_source_are_rejected(self):
        with self.assertRaises(ValueError):parse(fixture(),lambda block,size:b'')
        with self.assertRaises(ValueError):parse(fixture()[:-1],lambda block,size:block)


if __name__=='__main__':unittest.main()
