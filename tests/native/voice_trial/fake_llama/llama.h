#pragma once
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
enum ggml_log_level { GGML_LOG_LEVEL_NONE };
using llama_token = int32_t;
struct llama_vocab {};
struct llama_model {};
struct llama_memory { int tokens = 0; };
struct llama_context { unsigned capacity, batch; llama_memory memory; };
struct llama_model_params { int n_gpu_layers = 0; };
struct llama_context_params { unsigned n_ctx = 0, n_batch = 0; int n_threads = 0, n_threads_batch = 0; };
struct llama_batch { llama_token *tokens; int count; };
struct llama_sampler { std::vector<llama_sampler *> children; };
struct llama_sampler_chain_params {};
namespace fake {
inline int loads = 0, contexts = 0, browserDecodes = 0, resets = 0, grammarCreates = 0;
inline int requestedTokens = 0, failDecode = 0, failReset = 0, failGrammar = 0;
inline unsigned browserCapacity = 16384, browserBatch = 512;
inline char answer = '0';
inline bool malformedPiece = false, failLoad = false, mismatchTokenCount = false;
inline std::string lastGrammar;
}
inline void llama_log_set(void (*)(ggml_log_level, const char *, void *), void *) {}
inline void llama_backend_init() {}
inline llama_model_params llama_model_default_params() { return {}; }
inline llama_model *llama_model_load_from_file(const char *, llama_model_params) {
    ++fake::loads; static llama_model model; return fake::failLoad ? nullptr : &model;
}
inline const llama_vocab *llama_model_get_vocab(llama_model *) { static llama_vocab vocab; return &vocab; }
inline llama_context_params llama_context_default_params() { return {}; }
inline llama_context *llama_init_from_model(llama_model *, llama_context_params params) {
    ++fake::contexts;
    if (params.n_ctx == 16384) return new llama_context{fake::browserCapacity, fake::browserBatch, {}};
    return new llama_context{params.n_ctx, params.n_batch, {}};
}
inline int32_t llama_tokenize(const llama_vocab *, const char *text, int bytes, llama_token *ids,
                              int capacity, bool, bool) {
    int count = std::strcmp(text, "TEST") == 0 ? fake::requestedTokens : bytes / 4 + 1;
    if (!ids || capacity < count) return -count;
    for (int i = 0; i < count; ++i) ids[i] = i;
    return fake::mismatchTokenCount && std::strcmp(text, "TEST") == 0 ? count - 1 : count;
}
inline llama_batch llama_batch_get_one(llama_token *tokens, int count) { return {tokens, count}; }
inline int llama_decode(llama_context *context, llama_batch batch) {
    if (context->capacity != 1024) {
        ++fake::browserDecodes;
        if (fake::failDecode > 0 && fake::browserDecodes == fake::failDecode) return -1;
    }
    if (batch.count <= 0 || static_cast<unsigned>(batch.count) > context->batch ||
        context->memory.tokens + batch.count > static_cast<int>(context->capacity)) return -1;
    context->memory.tokens += batch.count;
    return 0;
}
inline llama_memory *llama_get_memory(llama_context *context) { return &context->memory; }
inline bool llama_memory_seq_rm(llama_memory *memory, int, int begin, int) {
    if (begin == 0) {
        ++fake::resets;
        if (fake::failReset > 0 && fake::resets == fake::failReset) return false;
    }
    memory->tokens = begin;
    return true;
}
inline void llama_memory_clear(llama_memory *memory, bool) { memory->tokens = 0; }
inline unsigned llama_n_ctx(const llama_context *context) { return context->capacity; }
inline unsigned llama_n_batch(const llama_context *context) { return context->batch; }
inline llama_sampler_chain_params llama_sampler_chain_default_params() { return {}; }
inline llama_sampler *llama_sampler_chain_init(llama_sampler_chain_params) { return new llama_sampler; }
inline llama_sampler *llama_sampler_init_grammar(const llama_vocab *, const char *grammar, const char *) {
    ++fake::grammarCreates;
    fake::lastGrammar = grammar;
    return fake::failGrammar ? nullptr : new llama_sampler;
}
inline llama_sampler *llama_sampler_init_greedy() { return new llama_sampler; }
inline void llama_sampler_chain_add(llama_sampler *chain, llama_sampler *sampler) { chain->children.push_back(sampler); }
inline int llama_sampler_sample(llama_sampler *, llama_context *, int) { return 0; }
inline void llama_sampler_free(llama_sampler *sampler) {
    for (auto child : sampler->children) llama_sampler_free(child);
    delete sampler;
}
inline int llama_token_to_piece(const llama_vocab *, llama_token, char *piece, int, int, bool) {
    piece[0] = fake::answer;
    return fake::malformedPiece ? 2 : 1;
}
