import unittest
from guard import synthetic, evaluate, candle_map, select, SOL

class GuardTests(unittest.TestCase):
    def test_isolated(self):
        r=synthetic("isolated")
        self.assertEqual((r["status"],r["target_pct"]),("ISOLATED_SPIKE",4.1))
        self.assertEqual(r["source"],"SYNTHETIC_OFFLINE")
    def test_corroborated(self):
        self.assertEqual(synthetic("corroborated")["status"],"CORROBORATED")
    def test_missing_is_not_flat(self):
        self.assertEqual(synthetic("missing")["status"],"INSUFFICIENT_DATA")
    def test_opposite_moves_not_quiet(self):
        self.assertEqual(synthetic("disagreement")["status"],"DIVERGENCE")
    def test_ignore_fake_empty_and_off_grid(self):
        self.assertEqual(candle_map([[120,1,1,1,1,0],[180,1,1,1,"2",1],[181,1,1,1,3,1],[240,1,1,1,"nan",1]]),{180:2})
    def test_pick_quote_side_unique_dex(self):
        def row(addr,dex,depth,base="other",quote=SOL):
            return {"attributes":{"address":addr,"name":addr,"reserve_in_usd":depth},
                    "relationships":{k:{"data":{"id":"solana_"+v}} for k,v in
                    {"base_token":base,"quote_token":quote,"dex":dex}.items()}}
        t,refs=select([row("A"*32,"a",5000),row("B"*32,"b",300000),row("C"*32,"b",400000),
                       row("D"*32,"c",200000),row("E"*32,"d",800000,quote="not-target")],SOL)
        self.assertEqual((t["side"],[r["address"] for r in refs]),("quote",["C"*32,"D"*32]))
    def test_target_must_share_counter_token(self):
        def row(addr, counter):
            return {"attributes":{"address":addr,"name":addr,"reserve_in_usd":5000},
                    "relationships":{k:{"data":{"id":"solana_"+v}} for k,v in
                    {"base_token":SOL,"quote_token":counter,"dex":"a"}.items()}}
        rows = [row("A"*32,"wrong"),row("B"*32,"matched")]
        self.assertEqual(select(rows,SOL,ref_counter="matched")[0]["address"],"B"*32)
        with self.assertRaises(ValueError):
            select(rows,SOL,target="A"*32,ref_counter="matched")
    def test_drop_symmetric(self):
        p=lambda name,dex,usd,v: {"address":name,"dex":dex,"reserve_usd":usd,"candles":{60:100,240:v}}
        self.assertEqual(evaluate(p("t","a",100,96),[p("r1","b",1e6,100),p("r2","c",1e6,100.1)],240)["status"],"ISOLATED_SPIKE")
    def test_deep_local_move_requires_review(self):
        p=lambda name,dex,v: {"address":name,"dex":dex,"reserve_usd":100000,"candles":{60:100,240:v}}
        self.assertEqual(evaluate(p("t","a",104),[p("r1","b",100),p("r2","c",100.1)],240)["status"],"DIVERGENCE")

if __name__ == "__main__":
    unittest.main()
