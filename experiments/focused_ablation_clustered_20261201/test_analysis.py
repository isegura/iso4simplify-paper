"""Statistical invariants tested with unequal source sizes and expanded rows."""
import unittest
import numpy as np
from scipy.stats import t
import analyze as a


class ClusteredAblationTests(unittest.TestCase):
    def setUp(self):
        # Source 0 has two references; sources 1/2 have one each.
        self.groups = np.array([0, 0, 1, 2])
        self.y = np.array([[1., 3.], [2., 7.], [5., 4.], [8., 10.]])
        self.sums = np.zeros((3, 2))
        self.counts = np.zeros((3, 2), dtype=int)
        for g, row in zip(self.groups, self.y):
            self.sums[g] += row
            self.counts[g] += 1

    def test_expanded_ols_cr1_and_t(self):
        x = np.tile(np.eye(2), (len(self.y), 1))
        y = self.y.ravel()
        groups = np.repeat(self.groups, 2)
        beta = np.linalg.lstsq(x, y, rcond=None)[0]
        residual = y-x@beta
        scores = np.array([x[groups == g].T @ residual[groups == g] for g in range(3)])
        bread = np.linalg.inv(x.T@x)
        covariance = 3/2 * 7/6 * bread @ scores.T @ scores @ bread
        actual, cov = a.fit_clustered(self.sums, self.counts)
        np.testing.assert_allclose(actual, beta, atol=1e-14)
        np.testing.assert_allclose(cov, covariance, atol=1e-14)
        result = a.test_contrasts(actual, cov, [[-1, 1]], [2])
        expected_se = np.sqrt(np.array([-1, 1]) @ covariance @ np.array([-1, 1]))
        self.assertAlmostEqual(result['p'][0], 2*t.sf(abs((beta[1]-beta[0])/expected_se), 2))

    def test_pair_weighting_not_equal_source_weighting(self):
        means, _ = a.fit_clustered(self.sums, self.counts)
        self.assertAlmostEqual(means[1]-means[0], np.diff(self.y, axis=1).mean())
        equal_source = np.mean(np.diff(self.sums/self.counts, axis=1))
        self.assertNotAlmostEqual(means[1]-means[0], equal_source)

    def test_bootstrap_against_explicit_repeated_rows(self):
        draws, intervals = a.cluster_bootstrap(self.sums, self.counts, ['d']*3, [[-1, 1]], repetitions=256, seed=42)
        repeated, _ = a.cluster_bootstrap(self.sums, self.counts, ['d']*3, [[-1, 1]], repetitions=256, seed=42)
        np.testing.assert_array_equal(draws, repeated)
        rng = np.random.default_rng(42)
        multiplicities = rng.multinomial(3, [1/3]*3, size=256)
        expanded = []
        for m in multiplicities:
            # Both references from source 0 are repeated by the SAME multiplicity.
            rows = np.repeat(self.y, m[self.groups], axis=0)
            expanded.append(float(np.diff(rows, axis=1).mean()))
        np.testing.assert_allclose(draws[:, 0], expanded, atol=1e-14)
        np.testing.assert_allclose(intervals[:, 0], np.quantile(expanded, [.025, .975]))

    def test_bh_separate_families(self):
        p = [.001, .01, .04, .2, .5, .9, .02, .03, .04, .8, .9, .99]
        actual = a.adjust_by_family(p*2, ['primary']*12+['secondary']*12)
        np.testing.assert_allclose(actual[:12], a.independent_bh(p))
        np.testing.assert_array_equal(actual[:12], actual[12:])

    def test_real_inventory_alignment_and_pair_estimand(self):
        cells, clusters, sums, counts, records, weights, _ = a.assemble()
        means, _ = a.fit_clustered(sums, counts)
        self.assertEqual(len(records), 24)
        self.assertEqual(len(cells), 30)
        self.assertEqual(records.groupby('family').size().tolist(), [12, 12])
        plaba = clusters[clusters.dataset == 'plaba']
        self.assertEqual((plaba.n_pairs.sum(), len(plaba), int((plaba.n_pairs == 2).sum())), (148, 110, 38))
        np.testing.assert_allclose(weights@means, records.direct_pair_delta, atol=1e-12)


if __name__ == '__main__':
    unittest.main()
