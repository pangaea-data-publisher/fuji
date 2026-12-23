# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

import fnmatch

from fuji_server.evaluators.fair_evaluator import FAIREvaluator
from fuji_server.helper.linked_vocab_helper import LinkedVocabHelper
from fuji_server.models.semantic_vocabulary import SemanticVocabulary
from fuji_server.models.semantic_vocabulary_output_inner import SemanticVocabularyOutputInner


class FAIREvaluatorSemanticVocabulary(FAIREvaluator):
    """
    A class to evaluate whether the metadata uses semantic resources (I1-02M).
    A child class of FAIREvaluator.
    ...

    Methods
    ------
    evaluate()
        This method will evaluate the metadata uses namespace of known semantic resources are present in
        the metadata of an object. These common namespaces such as RDF, RDFS, XSD, OWL, etc, will be
        excluded from the evaluation.
    """

    def __init__(self, fuji_instance):
        FAIREvaluator.__init__(self, fuji_instance)
        self.set_metric("FsF-I2-01M")
        self.outputs = []
        self.knownnamespaceuris = []

    def setCommunityRequirements(self):
        test_requirements = []
        reqsdefined = False
        if self.metric_tests[self.metric_identifier + "-2"].metric_test_requirements:
            test_requirements = self.metric_tests[self.metric_identifier + "-2"].metric_test_requirements[0]
        if test_requirements:
            community_vocabs = []
            if test_requirements.get("required"):
                test_required = []
                if isinstance(test_requirements.get("required"), list):
                    test_required = test_requirements.get("required")
                elif test_requirements.get("required").get("identifier"):
                    test_required = test_requirements.get("required").get("identifier")
                if not isinstance(test_required, list):
                    test_required = [test_required]
                reqsdefined = True
                self.logger.info(
                    "{} : Will exclusively consider community specific vocabularies which are specified in metrics -: {}".format(
                        self.metric_identifier, test_requirements.get("required")
                    )
                )
                for rq_vocab in test_required:
                    for kn_vocab in self.knownnamespaceuris:
                        if fnmatch.fnmatch(kn_vocab, rq_vocab):
                            community_vocabs.append(kn_vocab)
                if len(community_vocabs) > 0:
                    self.logger.info(
                        "{} : Namespaces of community specific vocabularies found -: {}".format(
                            self.metric_identifier, community_vocabs
                        )
                    )
                self.knownnamespaceuris = [x for x in self.knownnamespaceuris if x in community_vocabs]
        return reqsdefined

    def testSemanticNamespaceURIsAvailable(self):
        test_status = False
        if self.isTestDefined(self.metric_identifier + "-1"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-1")
            if self.fuji.namespace_uri or self.fuji.linked_namespace_uri:
                self.maturity = self.getTestConfigMaturity(self.metric_identifier + "-1")
                self.setMetricTestResults(self.metric_identifier + "-1", test_score, "pass")
                self.score.earned += test_status
                test_status = True
                self.setMetricTestResults(self.metric_identifier + "-1", test_score, "pass")
            else:
                self.logger.warning(
                    f"{self.metric_identifier} : NO namespaces of semantic vocabularies found in the metadata"
                )
        return test_status

    def classifyNamespaces(self, namespaces):
        """Looks up the namespaces in the vocabulary registries.
        -> ({namespace: name of the vocabulary}, {reason: [registered, but not counted]}, [not registered])"""
        lov_helper = LinkedVocabHelper(self.fuji.LINKED_VOCAB_INDEX)
        counted, not_counted, not_registered = {}, {}, []
        for ns_uri in namespaces:
            lov_entry = lov_helper.get_linked_vocab_by_iri(ns_uri, isnamespaceIRI=True)
            if not lov_entry:
                not_registered.append(ns_uri)
                continue
            reason = lov_helper.linked_vocab_index.non_vocabulary_reason(lov_entry)
            if reason:
                not_counted.setdefault(reason, []).append(ns_uri)
            else:
                counted[ns_uri] = lov_entry.get("name") or lov_entry.get("prefix") or lov_entry["namespace"]
        return counted, not_counted, not_registered

    @staticmethod
    def examples(namespaces, limit=20):
        """The namespaces for the log, long lists are cut"""
        namespaces = sorted(namespaces)
        more = f" and {len(namespaces) - limit} more" if len(namespaces) > limit else ""
        return f"{namespaces[:limit]}{more}"

    def testKnownSemanticResourcesUsed(self):
        test_status = False
        if self.isTestDefined(self.metric_identifier + "-2"):
            test_score = self.getTestConfigScore(self.metric_identifier + "-2")
            declared, linked = list(self.fuji.namespace_uri or []), list(self.fuji.linked_namespace_uri or [])
            namespaces = list(dict.fromkeys(declared + linked))
            if not namespaces:
                self.logger.info(
                    f"{self.metric_identifier} : Skipping lookup in vocabulary registries since no namespaces are left"
                )
            else:
                self.logger.info(
                    f"{self.metric_identifier} : Looking up {len(namespaces)} remaining namespace(s) in the vocabulary "
                    f"registries ({len(set(declared))} from structured metadata, {len(set(linked))} from links)"
                )
            # each namespace is reported once: counted, registered but no semantic resource, or not registered
            counted, not_counted, not_registered = self.classifyNamespaces(namespaces)
            for reason, excluded in not_counted.items():
                self.logger.info(
                    f"{self.metric_identifier} : Not counted, registered but no semantic resource ({reason}) -: "
                    + self.examples(excluded)
                )
            if not_registered:
                self.logger.info(
                    f"{self.metric_identifier} : Not counted, not listed in a vocabulary registry -: "
                    + self.examples(not_registered)
                )
            self.knownnamespaceuris.extend(ns for ns in counted if ns not in self.knownnamespaceuris)

            communityspecsdefined = self.setCommunityRequirements()
            if self.knownnamespaceuris:
                test_status = True
                self.score.earned += test_score
                self.maturity = self.getTestConfigMaturity(self.metric_identifier + "-2")
                self.setMetricTestResults(self.metric_identifier + "-2", test_score, "pass")
                self.logger.log(
                    self.fuji.LOG_SUCCESS,
                    f"{self.metric_identifier} : Registered vocabularies found -: "
                    + self.examples(f"{counted.get(ns, ns)} ({ns})" for ns in self.knownnamespaceuris),
                )
                for e in self.knownnamespaceuris:
                    self.outputs.append(SemanticVocabularyOutputInner(namespace=e, is_namespace_active=True))
            elif communityspecsdefined and counted:
                self.logger.warning(
                    f"{self.metric_identifier} : NO community specific vocabulary found, the registered vocabularies "
                    "are not among those required by the metric -: " + self.examples(counted)
                )
            elif namespaces:
                number_excluded = sum(len(excluded) for excluded in not_counted.values())
                self.logger.warning(
                    f"{self.metric_identifier} : NO registered vocabulary found: {number_excluded} namespace(s) are "
                    f"registered but no semantic resources, {len(not_registered)} are not registered"
                )
            else:
                self.logger.warning(f"{self.metric_identifier} : NO namespaces of vocabularies found in the metadata")

        return test_status

    def removeDefaultVocabularies(self, vocablist):
        """-> (remaining namespaces, common namespaces of default_namespaces.txt), both without duplicates"""
        vocablist = list(dict.fromkeys(x.strip().rstrip("/#") for x in vocablist))
        excluded = [n for n in vocablist if any(n.startswith(i) for i in self.fuji.DEFAULT_NAMESPACES)]
        return [n for n in vocablist if n not in excluded], excluded

    async def evaluate(self):
        self.result = SemanticVocabulary(
            id=self.metric_number, metric_identifier=self.metric_identifier, metric_name=self.metric_name
        )

        test_status = "fail"
        # remove duplicates and default namespaces
        self.fuji.namespace_uri, common = self.removeDefaultVocabularies(self.fuji.namespace_uri)
        self.fuji.linked_namespace_uri, common_linked = self.removeDefaultVocabularies(self.fuji.linked_namespace_uri)
        common = set(common + common_linked)
        if common:
            self.logger.info(
                f"{self.metric_identifier} : Not counted, common namespaces (default_namespaces.txt) -: "
                + self.examples(common)
            )

        if self.testSemanticNamespaceURIsAvailable():
            test_status = "pass"
        if self.testKnownSemanticResourcesUsed():
            test_status = "pass"

        self.result.test_status = test_status
        self.result.score = self.score
        self.result.metric_tests = self.metric_tests
        self.result.maturity = self.maturity
        self.result.output = self.outputs
        return self.result
