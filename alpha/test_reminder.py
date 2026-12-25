import unittest
import AI_Reminder as bot

class Tests(unittest.TestCase):
    def setUp(self):
        self.s = bot.seed(0)
        bot.respond(self.s, "/start", 0)

    def test_labels(self):
        self.assertEqual([r[1]["label"] for r in bot.ranked(self.s,0)], [2,1,0])

    def test_rules(self):
        for i,h in enumerate([168,72,12]):
            for j,n in enumerate([1,5,10]):
                for k,d in enumerate([1,5,10]):
                    score,_,rules = bot.infer(h,n,d)
                    self.assertEqual(score,25*i+10*j+10*k+10)
                    self.assertEqual(len(rules),1)

    def test_weighted(self):
        self.assertEqual(bot.infer(8,3,26/3)[0],75.71)

    def test_survey(self):
        other = bot.seed(0)
        for cmd in ["/kesulitan 1","11","6","8","7"]:
            bot.respond(self.s,cmd,0)
        self.assertEqual(self.s["tasks"][0]["values"],[6,8,7])
        self.assertEqual(other["tasks"][0]["values"],[8,9,9])

    def test_attendance(self):
        self.assertTrue(bot.reminders(self.s,1800))
        self.assertFalse(bot.reminders(self.s,1801))
        self.assertTrue(bot.reminders(self.s,3000))
        self.assertFalse(bot.reminders(self.s,3600))

    def test_present(self):
        bot.respond(self.s,"/hadir",0)
        self.assertFalse(bot.reminders(self.s,1800))

    def test_pause(self):
        bot.respond(self.s,"/pause",0)
        self.assertFalse(bot.reminders(self.s,10800))
        bot.respond(self.s,"/resume",10800)
        self.assertTrue(bot.reminders(self.s,10800))
        self.assertFalse(bot.reminders(self.s,10801))

    def test_done(self):
        bot.respond(self.s,"/selesai 1",0)
        self.assertFalse(bot.reminders(self.s,10800))
        self.assertEqual(len(bot.ranked(self.s,0)),2)
        self.assertFalse(bot.ranked(self.s,169*3600))

