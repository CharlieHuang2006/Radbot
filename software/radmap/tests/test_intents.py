import unittest, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cmd_sender import CmdSender, ARM_POSES, TOOL_ACTS

def mk():
    c = CmdSender.__new__(CmdSender); c.sent = []
    c._send_body = lambda body: c.sent.append(body)
    return c

class TestIntents(unittest.TestCase):
    def test_arm_pose_sent(self):
        c = mk(); self.assertEqual(c.intent("arm", "stow"), b"arm stow"); self.assertEqual(c.sent, ["arm stow"])
    def test_arm_rejects_joint_angle(self):
        c = mk()
        with self.assertRaises(ValueError): c.intent("arm", "45")
        self.assertEqual(c.sent, [])
    def test_tool_mark_ok(self):
        c = mk(); c.intent("tool", "mark"); self.assertEqual(c.sent, ["tool mark"])
    def test_crab_rejects_up(self):
        c = mk()
        with self.assertRaises(ValueError): c.intent("crab", "up")
        self.assertEqual(c.sent, [])
    def test_unknown_intent(self):
        c = mk()
        with self.assertRaises(ValueError): c.intent("fly", "left")
    def test_tables(self):
        self.assertEqual(ARM_POSES, ("stow", "look", "reach", "press")); self.assertEqual(TOOL_ACTS, ("grip", "release", "mark"))
if __name__ == "__main__": unittest.main()
