// Exercise the real adapter with deterministic tokenization and decoder failures.
#include "../../../native/voice_trial/FastModel.cpp"
#include <cassert>
#include <iostream>

int main() {
    assert(fast_browser("TEST", "root ::= [01A]") == -1);
    assert(fast_load("synthetic.gguf"));
    assert(fast_load("synthetic.gguf"));
    assert(fake::loads == 1 && fake::contexts == 2);
    assert(browserContext->memory.tokens == 0);
    const int prefixBefore = prefixCount;
    fake::requestedTokens = 16383;
    fake::answer = 'P';
    assert(fast_browser("TEST", "root ::= [01BP]") == 'P');
    assert(browserContext->memory.tokens == 0 && prefixCount == prefixBefore);
    fake::requestedTokens = 16384;
    const int before = fake::browserDecodes;
    assert(fast_browser("TEST", "root ::= [01BP]") == -1);
    assert(fake::browserDecodes == before && browserContext->memory.tokens == 0);
    fake::requestedTokens = 513;
    assert(fast_browser("TEST", "root ::= [01BP]") == 'P');
    assert(fake::browserDecodes == before + 2);
    fake::answer = 'A';
    assert(fast_browser("TEST", "root ::= [01BP]") == -1);
    fake::answer = 'B';
    assert(fast_browser("TEST", "root ::= [01BP]") == 'B');
    assert(fake::lastGrammar == "root ::= [01BP]");
    for (auto invalid : {"root ::= [01BA]", "root ::= [01Q]", "root ::= [0A]", "root ::= [01AA]", "root ::= [01] evil"}) {
        assert(fast_browser("TEST", invalid) == -1);
        assert(browserContext->memory.tokens == 0);
    }
    fake::failDecode = fake::browserDecodes + 2;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    assert(browserContext->memory.tokens == 0);
    fake::failDecode = 0;
    fake::failGrammar = 1;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    assert(browserContext->memory.tokens == 0);
    fake::failGrammar = 0;
    fake::mismatchTokenCount = true;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    fake::mismatchTokenCount = false;
    fake::malformedPiece = true;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    assert(browserContext->memory.tokens == 0);
    fake::malformedPiece = false;
    fake::answer = '0';
    assert(fast_label("\"public synthetic request\"") == 0);
    assert(fast_browser("TEST", "root ::= [01B]") == '0');
    assert(prefixCount == prefixBefore);
    // Cleanup failure poisons the context even when inference had a valid result.
    fake::failReset = fake::resets + 2;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    assert(!browserUsable);
    const int stopped = fake::browserDecodes;
    assert(fast_browser("TEST", "root ::= [01B]") == -1);
    assert(fake::browserDecodes == stopped);
    assert(!fast_load("synthetic.gguf") && fake::loads == 1);
    std::cout << "FastModelChecks isolated OK\n";
}
