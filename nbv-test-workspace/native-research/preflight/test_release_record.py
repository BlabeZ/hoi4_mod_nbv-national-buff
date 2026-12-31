"""Local format checks independent of Steam, the C# compiler and a game install."""
from hashlib import sha256
import json
import unittest

if __package__:
    from .build_guard import body_for, packet_for
else:
    from build_guard import body_for, packet_for


class ReleaseRecord(unittest.TestCase):
    def test_reproducible_order_and_exact_body(self):
        first = {"format": 5, "name": "国家修正统计", "required": {"b": "B", "a": "A"}}
        second = {"required": {"a": "A", "b": "B"}, "name": first["name"], "format": 5}
        packet = packet_for(first)
        self.assertEqual(packet, packet_for(second))
        body = body_for(packet)
        self.assertEqual(json.loads(body), first)
        self.assertEqual(packet, b"NBV5 " + sha256(body).hexdigest().encode("ascii") + b"\n" + body)

    def test_reject_corruption_and_older_layouts(self):
        packet = packet_for({"format": 5, "sequence": 1})
        for data in (b"", packet[:70], packet[:-1], packet + b"\n",
                     packet.replace(b"NBV5 ", b"NBV4 "), packet.replace(b"\n", b"\r\n"),
                     packet.replace(b'"sequence": 1', b'"sequence": 2'),
                     packet[:5] + b"0" * 64 + packet[69:]):
            with self.subTest(header=data[:10], size=len(data)), self.assertRaises(ValueError):
                body_for(data)

    def test_same_limit_for_writer_and_reader(self):
        maximum = 256 * 1024
        padding = maximum - len(packet_for({"value": ""}))
        payload = {"value": "a" * padding}
        full = packet_for(payload)
        self.assertEqual(len(full), maximum)
        self.assertEqual(json.loads(body_for(full)), payload)
        with self.assertRaises(ValueError):
            packet_for({"value": payload["value"] + "b"})
        # A matching checksum alone cannot make an oversized record valid.
        oversized = body_for(full) + b"\n"
        with self.assertRaises(ValueError):
            body_for(b"NBV5 " + sha256(oversized).hexdigest().encode("ascii") + b"\n" + oversized)


if __name__ == "__main__":
    unittest.main()
