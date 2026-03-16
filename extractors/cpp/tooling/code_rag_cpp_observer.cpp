#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <numeric>
#include <optional>
#include <regex>
#include <sstream>
#include <string>
#include <vector>
#if defined(CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING)
#include <llvm/ADT/Optional.h>
#endif

#if defined(CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING)
#include <clang/AST/ASTConsumer.h>
#include <clang/AST/ASTContext.h>
#include <clang/AST/CXXInheritance.h>
#include <clang/AST/DeclCXX.h>
#include <clang/AST/RecursiveASTVisitor.h>
#include <clang/Basic/SourceManager.h>
#include <clang/Frontend/CompilerInstance.h>
#include <clang/Frontend/FrontendActions.h>
#include <clang/Lex/PPCallbacks.h>
#include <clang/Lex/Preprocessor.h>
#include <clang/Tooling/Tooling.h>

namespace clang_tooling_observer {

struct ObserverSymbol {
    std::string kind;
    std::string name;
    std::string qualified_name;
    std::string signature;
    std::string source_kind;
    std::vector<std::string> bases;
    unsigned line_start{1};
    unsigned line_end{1};
};
    unsigned line_end{1};
};

struct ObserverState {
    std::vector<std::string> includes;
    std::vector<ObserverSymbol> symbols;
};

class IncludeCallbacks : public clang::PPCallbacks {
public:
    IncludeCallbacks(ObserverState& state, clang::SourceManager& source_manager) : state_(state), source_manager_(source_manager) {}

    void InclusionDirective(
        clang::SourceLocation hash_loc,
        const clang::Token&,
        clang::StringRef file_name,
        bool,
        clang::CharSourceRange,
        llvm::Optional<clang::FileEntryRef>,
        clang::StringRef,
        clang::StringRef,
        const clang::Module*,
        clang::SrcMgr::CharacteristicKind) override {
        if (!source_manager_.isWrittenInMainFile(source_manager_.getExpansionLoc(hash_loc))) return;
        state_.includes.push_back(file_name.str());
    }

private:
    ObserverState& state_;
    clang::SourceManager& source_manager_;
};

class SymbolVisitor : public clang::RecursiveASTVisitor<SymbolVisitor> {
public:
    SymbolVisitor(ObserverState& state, clang::ASTContext& context) : state_(state), context_(context) {}

    bool VisitNamespaceDecl(clang::NamespaceDecl* decl) {
        if (!decl || decl->isImplicit() || !in_main_file(decl)) return true;
        add_symbol("namespace", decl->getNameAsString(), decl->getQualifiedNameAsString(), "definition", decl);
        return true;
    }

    bool VisitCXXRecordDecl(clang::CXXRecordDecl* decl) {
        if (!decl || !decl->getIdentifier() || !in_main_file(decl)) return true;
        std::vector<std::string> bases;
        for (const auto& base : decl->bases()) {
            bases.push_back(base.getType().getAsString());
        }
        add_symbol("class", decl->getNameAsString(), decl->getQualifiedNameAsString(), decl->isThisDeclarationADefinition() ? "definition" : "declaration", decl, bases);
        return true;
    }

    bool VisitFunctionDecl(clang::FunctionDecl* decl) {
        if (!decl || !decl->getIdentifier() || llvm::isa<clang::CXXMethodDecl>(decl) || !in_main_file(decl)) return true;
        add_symbol("function", decl->getNameAsString(), decl->getQualifiedNameAsString(), decl->isThisDeclarationADefinition() ? "definition" : "declaration", decl);
        return true;
    }

    bool VisitCXXMethodDecl(clang::CXXMethodDecl* decl) {
        if (!decl || !decl->getIdentifier() || !in_main_file(decl)) return true;
        add_symbol("method", decl->getNameAsString(), decl->getQualifiedNameAsString(), decl->isThisDeclarationADefinition() ? "definition" : "declaration", decl);
        return true;
    }

private:
    bool in_main_file(const clang::Decl* decl) const {
        return context_.getSourceManager().isWrittenInMainFile(context_.getSourceManager().getExpansionLoc(decl->getLocation()));
    }

    void add_symbol(const std::string& kind, const std::string& name, const std::string& qualified_name, const std::string& source_kind, const clang::Decl* decl, const std::vector<std::string>& bases = {}) {
        auto& sm = context_.getSourceManager();
        auto begin = sm.getExpansionLoc(decl->getBeginLoc());
        auto end = sm.getExpansionLoc(decl->getEndLoc());
        unsigned line_start = begin.isValid() ? sm.getSpellingLineNumber(begin) : 1;
        unsigned line_end = end.isValid() ? sm.getSpellingLineNumber(end) : line_start;
        state_.symbols.push_back({kind, name, qualified_name, qualified_name, source_kind, bases, line_start, line_end});
    }

    ObserverState& state_;
    clang::ASTContext& context_;
};

class ObserverConsumer : public clang::ASTConsumer {
public:
    explicit ObserverConsumer(ObserverState& state) : state_(state) {}
    void HandleTranslationUnit(clang::ASTContext& context) override {
        SymbolVisitor visitor(state_, context);
        visitor.TraverseDecl(context.getTranslationUnitDecl());
    }
private:
    ObserverState& state_;
};

class ObserverAction : public clang::ASTFrontendAction {
public:
    explicit ObserverAction(ObserverState& state) : state_(state) {}
    std::unique_ptr<clang::ASTConsumer> CreateASTConsumer(clang::CompilerInstance& ci, llvm::StringRef) override {
        ci.getPreprocessor().addPPCallbacks(std::make_unique<IncludeCallbacks>(state_, ci.getSourceManager()));
        return std::make_unique<ObserverConsumer>(state_);
    }
private:
    ObserverState& state_;
};

bool run_observer(const std::string& source, const std::vector<std::string>& args, const std::string& file_name, ObserverState& state) {
    return clang::tooling::runToolOnCodeWithArgs(std::make_unique<ObserverAction>(state), source, args, file_name);
}

}  // namespace clang_tooling_observer
#endif


namespace {

std::string json_escape(const std::string& value) {
    std::string out;
    out.reserve(value.size() + 8);
    for (char ch : value) {
        switch (ch) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default: out += ch; break;
        }
    }
    return out;
}

std::optional<std::string> extract_json_string(const std::string& payload, const std::string& key) {
    std::regex pattern("\"" + key + "\"\\s*:\\s*\"([^\"]*)\"");
    std::smatch match;
    if (std::regex_search(payload, match, pattern) && match.size() >= 2) {
        return match[1].str();
    }
    return std::nullopt;
}


std::vector<std::string> extract_json_array_strings(const std::string& payload, const std::string& key) {
    std::vector<std::string> items;
    std::regex outer("\"" + key + "\"\s*:\s*\[([^\]]*)\]");
    std::smatch match;
    if (!std::regex_search(payload, match, outer) || match.size() < 2) return items;
    std::regex inner("\"([^\"]*)\"");
    auto begin = std::sregex_iterator(match[1].first, match[1].second, inner);
    auto end = std::sregex_iterator();
    for (auto it = begin; it != end; ++it) {
        if (it->size() >= 2) items.push_back((*it)[1].str());
    }
    return items;
}

std::string module_name_from_path(const std::string& file_path) {
    auto slash_fixed = file_path;
    for (char& ch : slash_fixed) {
        if (ch == '\\') ch = '/';
    }
    auto dot = slash_fixed.find_last_of('.');
    std::string without_suffix = dot == std::string::npos ? slash_fixed : slash_fixed.substr(0, dot);
    for (char& ch : without_suffix) {
        if (ch == '/') ch = '.';
    }
    return without_suffix;
}

std::string module_name_from_include(const std::string& file_path) {
    return module_name_from_path(file_path);
}

std::string fnv1a_hex(const std::string& text) {
    uint64_t hash = 1469598103934665603ULL;
    for (unsigned char ch : text) {
        hash ^= ch;
        hash *= 1099511628211ULL;
    }
    std::ostringstream out;
    out << std::hex;
    out.width(16);
    out.fill('0');
    out << hash;
    return out.str();
}

struct IncludeItem {
    std::string include_name;
    std::string module_name;
};

struct SymbolItem {
    std::string kind;
    std::string name;
    std::string qualpath;
    std::string qualified_name;
    std::string symbol_id;
    std::string signature;
    std::string source_kind;
    std::vector<std::string> bases;
    int line_start{1};
    int line_end{1};
};

struct ScopeFrame {
    std::string kind;
    std::string name;
    std::string qualpath;
    std::string symbol_id;
    int depth{0};
};

std::string language_from_path(const std::string& file_path) {
    if (file_path.size() >= 2) {
        auto suffix = file_path.substr(file_path.find_last_of('.'));
        if (suffix == ".c" || suffix == ".h") return "c";
    }
    return "cpp";
}

std::vector<std::string> split_lines(const std::string& source) {
    std::vector<std::string> lines;
    std::stringstream stream(source);
    for (std::string line; std::getline(stream, line);) {
        lines.push_back(line);
    }
    if (lines.empty()) lines.push_back("");
    return lines;
}

std::string join_namespaces(const std::vector<ScopeFrame>& scopes) {
    std::string out;
    for (const auto& scope : scopes) {
        if (scope.kind != "namespace") continue;
        if (!out.empty()) out += ".";
        out += scope.name;
    }
    return out;
}

std::vector<IncludeItem> scan_includes(const std::vector<std::string>& lines) {
    std::regex include_re(R"(^\s*#\s*include\s+[<\"]([^>\"]+)[>\"])");
    std::vector<IncludeItem> items;
    for (const auto& line : lines) {
        std::smatch match;
        if (std::regex_search(line, match, include_re) && match.size() >= 2) {
            auto include_name = match[1].str();
            items.push_back({include_name, module_name_from_include(include_name)});
        }
    }
    return items;
}

std::vector<SymbolItem> scan_symbols(const std::string& repo_id, const std::string& file_path, const std::string& module_name, const std::vector<std::string>& lines) {
    std::regex ns_re(R"(^\s*namespace\s+([A-Za-z_][\w]*)\s*\{)");
    std::regex class_re(R"(^\s*(class|struct)\s+([A-Za-z_][\w]*)\s*(?:\:\s*([^\{]+))?\s*\{?)");
    std::regex fn_re(R"(^\s*(?:inline\s+|static\s+|virtual\s+|constexpr\s+|friend\s+|extern\s+)*(?:[A-Za-z_][\w:<>,~\*&\s]*?)\s+([A-Za-z_~][\w:~]*)\s*\(([^\)]*)\)\s*(?:const|noexcept|override|final|\s)*(?:\{|;).*$)");

    std::vector<ScopeFrame> scopes;
    int brace_depth = 0;
    std::vector<SymbolItem> items;

    auto current_qual = [&]() {
        std::string out;
        for (const auto& scope : scopes) {
            if (scope.kind == "module") continue;
            if (!out.empty()) out += ".";
            out += scope.name;
        }
        return out;
    };

    for (size_t idx = 0; idx < lines.size(); ++idx) {
        const auto& line = lines[idx];
        std::smatch match;
        if (std::regex_search(line, match, ns_re) && match.size() >= 2) {
            std::string name = match[1].str();
            std::string qualpath = current_qual().empty() ? name : current_qual() + "." + name;
            std::string qn = module_name + "." + qualpath;
            items.push_back({"namespace", name, qualpath, qn, fnv1a_hex(repo_id + ":" + module_name + ":" + qualpath + ":namespace"), "namespace " + name, "definition", {}, static_cast<int>(idx + 1), static_cast<int>(idx + 1)});
            scopes.push_back({"namespace", name, qualpath, items.back().symbol_id, brace_depth + 1});
        } else if (std::regex_search(line, match, class_re) && match.size() >= 3) {
            std::string name = match[2].str();
            std::string qualpath = current_qual().empty() ? name : current_qual() + "." + name;
            std::string qn = module_name + "." + qualpath;
            std::vector<std::string> bases;
            if (match.size() >= 4) {
                std::stringstream ss(match[3].str());
                for (std::string part; std::getline(ss, part, ','); ) {
                    std::stringstream token_stream(part);
                    std::string token;
                    std::string last;
                    while (token_stream >> token) last = token;
                    if (!last.empty()) bases.push_back(last);
                }
            }
            items.push_back({"class", name, qualpath, qn, fnv1a_hex(repo_id + ":" + module_name + ":" + qualpath + ":class"), match[0].str(), line.find('{') != std::string::npos ? "definition" : "declaration", bases, static_cast<int>(idx + 1), static_cast<int>(idx + 1)});
            if (line.find('{') != std::string::npos) {
                scopes.push_back({"class", name, qualpath, items.back().symbol_id, brace_depth + 1});
            }
        } else if (std::regex_search(line, match, fn_re) && match.size() >= 3) {
            std::string raw_name = match[1].str();
            std::string simple_name = raw_name;
            std::string qualpath;
            auto sep = raw_name.find("::");
            if (sep != std::string::npos) {
                for (char& ch : raw_name) {
                    if (ch == ':') ch = '.';
                }
                while (raw_name.find("..") != std::string::npos) raw_name.replace(raw_name.find(".."), 2, ".");
                qualpath = raw_name;
                simple_name = qualpath.substr(qualpath.find_last_of('.') + 1);
            } else {
                auto prefix = current_qual();
                qualpath = prefix.empty() ? simple_name : prefix + "." + simple_name;
            }
            std::string qn = module_name + "." + qualpath;
            bool is_method = qualpath.find('.') != std::string::npos;
            items.push_back({is_method ? "method" : "function", simple_name, qualpath, qn, fnv1a_hex(repo_id + ":" + module_name + ":" + qualpath + ":" + (is_method ? "method" : "function")), raw_name + "(" + match[2].str() + ")", line.find('{') != std::string::npos ? "definition" : "declaration", {}, static_cast<int>(idx + 1), static_cast<int>(idx + 1)});
        }
        for (char ch : line) {
            if (ch == '{') ++brace_depth;
            if (ch == '}') --brace_depth;
        }
        while (!scopes.empty() && brace_depth < scopes.back().depth) {
            scopes.pop_back();
        }
    }
    return items;
}


std::string resolve_base_qn(const std::string& module_name, const std::string& class_qn, const std::string& base_name, const std::vector<SymbolItem>& symbols) {
    std::string bare = base_name;
    auto sep = bare.find("::");
    if (sep != std::string::npos) {
        bare = bare.substr(sep + 2);
    }
    for (const auto& symbol : symbols) {
        if ((symbol.kind == "class" || symbol.kind == "struct") &&
            (symbol.qualified_name == module_name + "." + base_name || symbol.qualified_name.size() >= bare.size() + 1 && symbol.qualified_name.rfind("." + bare) == symbol.qualified_name.size() - bare.size() - 1)) {
            return symbol.qualified_name;
        }
    }
    return {};
}

std::vector<std::string> build_hierarchy_edges(const std::string& module_name, const std::vector<SymbolItem>& symbols) {
    std::vector<std::string> edges;
    for (const auto& symbol : symbols) {
        if (symbol.kind != "class" && symbol.kind != "struct") continue;
        for (const auto& base : symbol.bases) {
            auto base_qn = resolve_base_qn(module_name, symbol.qualified_name, base, symbols);
            if (base_qn.empty()) continue;
            auto source_id = symbol.symbol_id;
            auto target_id = fnv1a_hex("tooling:" + module_name + ":" + base_qn.substr(module_name.size() + 1) + ":class");
            edges.push_back(std::string("{\"type\":\"INHERITS\",\"source\":\"") + json_escape(source_id) + "\",\"target\":\"" + json_escape(target_id) + "\",\"properties\":{\"confidence\":0.8,\"resolution_kind\":\"tooling_same_file_hierarchy\"}}" );
            for (const auto& derived_method : symbols) {
                if (derived_method.kind != "method") continue;
                if (derived_method.qualified_name.rfind(symbol.qualified_name + ".", 0) != 0) continue;
                for (const auto& base_method : symbols) {
                    if (base_method.kind != "method") continue;
                    if (base_method.qualified_name != base_qn + "." + derived_method.name) continue;
                    edges.push_back(std::string("{\"type\":\"OVERRIDES\",\"source\":\"") + json_escape(derived_method.symbol_id) + "\",\"target\":\"" + json_escape(base_method.symbol_id) + "\",\"properties\":{\"confidence\":0.7,\"resolution_kind\":\"tooling_same_file_override\"}}" );
                }
            }
        }
    }
    return edges;
}

std::string build_observe_v1(const std::string& file_path, const std::string& source, const std::vector<IncludeItem>& includes_override = {}, const std::vector<SymbolItem>& symbols_override = {}) {
    const std::string repo_id = "tooling";
    const std::string module_name = module_name_from_path(file_path);
    const std::string language = language_from_path(file_path);
    const std::string file_node = "file:" + repo_id + ":" + file_path;
    const std::string module_id = fnv1a_hex(repo_id + ":" + module_name + ":" + module_name + ":module");
    auto lines = split_lines(source);
    auto includes = includes_override.empty() ? scan_includes(lines) : includes_override;
    auto symbols = symbols_override.empty() ? scan_symbols(repo_id, file_path, module_name, lines) : symbols_override;
    auto hierarchy_edges = build_hierarchy_edges(module_name, symbols);

    std::ostringstream out;
    out << "{\"status\":\"ok\",\"mode\":\"observe_v1\",\"result\":{";
    out << "\"language\":\"" << json_escape(language) << "\",";
    out << "\"module_name\":\"" << json_escape(module_name) << "\",";
    out << "\"graph_nodes\":[";
    out << "{\"id\":\"" << json_escape(file_node) << "\",\"labels\":[\"File\"],\"file_path\":\"" << json_escape(file_path) << "\",\"module_name\":\"" << json_escape(module_name) << "\",\"language\":\"" << json_escape(language) << "\"},";
    out << "{\"id\":\"" << json_escape(module_id) << "\",\"labels\":[\"Symbol\"],\"symbol_id\":\"" << json_escape(module_id) << "\",\"kind\":\"module\",\"name\":\"" << json_escape(module_name.substr(module_name.find_last_of('.') == std::string::npos ? 0 : module_name.find_last_of('.') + 1)) << "\",\"qualpath\":\"" << json_escape(module_name) << "\",\"qualified_name\":\"" << json_escape(module_name) << "\",\"file_path\":\"" << json_escape(file_path) << "\",\"module_name\":\"" << json_escape(module_name) << "\",\"line_start\":1,\"line_end\":1,\"signature\":\"" << json_escape(module_name) << "\",\"version_hash\":\"tooling\",\"metadata\":{\"language\":\"" << json_escape(language) << "\",\"source_kind\":\"definition\"}}";
    for (const auto& item : symbols) {
        out << ",{\"id\":\"" << json_escape(item.symbol_id) << "\",\"labels\":[\"Symbol\"";
        if (item.kind == "function" || item.kind == "method") out << ",\"Function\"";
        if (item.kind == "class") out << ",\"Class\"";
        out << "],\"symbol_id\":\"" << json_escape(item.symbol_id) << "\",\"kind\":\"" << json_escape(item.kind) << "\",\"name\":\"" << json_escape(item.name) << "\",\"qualpath\":\"" << json_escape(item.qualpath) << "\",\"qualified_name\":\"" << json_escape(item.qualified_name) << "\",\"file_path\":\"" << json_escape(file_path) << "\",\"module_name\":\"" << json_escape(module_name) << "\",\"line_start\":" << item.line_start << ",\"line_end\":" << item.line_end << ",\"signature\":\"" << json_escape(item.signature) << "\",\"version_hash\":\"tooling\",\"metadata\":{\"language\":\"" << json_escape(language) << "\",\"source_kind\":\"" << json_escape(item.source_kind) << "\"";
        if (!item.bases.empty()) {
            out << ",\"bases\":[";
            for (size_t i = 0; i < item.bases.size(); ++i) {
                if (i) out << ",";
                out << "\"" << json_escape(item.bases[i]) << "\"";
            }
            out << "]";
        }
        out << "}}";
    }
    for (const auto& include : includes) {
        const std::string include_id = fnv1a_hex(repo_id + ":" + include.module_name + ":" + include.module_name + ":module");
        out << ",{\"id\":\"" << json_escape(include_id) << "\",\"labels\":[\"Symbol\"],\"symbol_id\":\"" << json_escape(include_id) << "\",\"kind\":\"module\",\"name\":\"" << json_escape(include.module_name.substr(include.module_name.find_last_of('.') == std::string::npos ? 0 : include.module_name.find_last_of('.') + 1)) << "\",\"qualpath\":\"" << json_escape(include.module_name) << "\",\"qualified_name\":\"" << json_escape(include.module_name) << "\",\"file_path\":\"" << json_escape(include.include_name) << "\",\"module_name\":\"" << json_escape(include.module_name) << "\",\"line_start\":1,\"line_end\":1,\"signature\":\"" << json_escape(include.include_name) << "\",\"version_hash\":\"tooling\",\"metadata\":{\"language\":\"" << json_escape(language) << "\",\"include_placeholder\":true}}";
    }
    out << "],\"graph_edges\":[";
    out << "{\"type\":\"DEFINES\",\"source\":\"" << json_escape(file_node) << "\",\"target\":\"" << json_escape(module_id) << "\",\"properties\":{\"version_hash\":\"tooling\"}}";
    for (const auto& item : symbols) {
        out << ",{\"type\":\"CONTAINS\",\"source\":\"" << json_escape(module_id) << "\",\"target\":\"" << json_escape(item.symbol_id) << "\",\"properties\":{\"order\":0}}";
    }
    for (const auto& include : includes) {
        const std::string include_id = fnv1a_hex(repo_id + ":" + include.module_name + ":" + include.module_name + ":module");
        out << ",{\"type\":\"IMPORTS\",\"source\":\"" << json_escape(module_id) << "\",\"target\":\"" << json_escape(include_id) << "\",\"properties\":{\"confidence\":1.0,\"resolution_kind\":\"include\"}}";
    }
    for (const auto& edge : hierarchy_edges) {
        out << "," << edge;
    }
    out << "],\"chunks\":[";
    bool first = true;
    for (const auto& item : symbols) {
        if (item.kind != "function" && item.kind != "method" && item.kind != "class") continue;
        if (!first) out << ",";
        first = false;
        std::string content = item.signature;
        if (static_cast<size_t>(item.line_start - 1) < lines.size()) content = lines[static_cast<size_t>(item.line_start - 1)];
        out << "{\"symbol_id\":\"" << json_escape(item.symbol_id) << "\",\"qualified_name\":\"" << json_escape(item.qualified_name) << "\",\"chunk_type\":\"" << json_escape(item.kind) << "\",\"line_start\":" << item.line_start << ",\"line_end\":" << item.line_end << ",\"content\":\"" << json_escape(content) << "\"}";
    }
    out << "],\"module_dependencies\":[";
    for (size_t i = 0; i < includes.size(); ++i) {
        if (i) out << ",";
        out << "{\"src_module\":\"" << json_escape(module_name) << "\",\"dst_module\":\"" << json_escape(includes[i].module_name) << "\",\"edge_kind\":\"include\",\"confidence\":1.0,\"condition_tag\":\"unconditional\",\"include_name\":\"" << json_escape(includes[i].include_name) << "\",\"resolved_path\":\"" << json_escape(includes[i].include_name) << "\"}";
    }
    out << "],\"warnings\":[\"cpp_tooling_binary_minimal\"]}}";
    return out.str();
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<std::string> args(argv, argv + argc);
    if (args.size() > 1 && args[1] == "--version") {
#if defined(CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING)
        std::cout << "code_rag_cpp_observer libtooling-enabled 0.5" << std::endl;
#else
        std::cout << "code_rag_cpp_observer scaffold 0.5" << std::endl;
#endif
        return 0;
    }
    if (args.size() > 1 && args[1] == "--help") {
        std::cout << "usage: code_rag_cpp_observer --stdin-command" << std::endl;
        return 0;
    }
    if (args.size() > 1 && args[1] == "--stdin-command") {
        std::ostringstream buffer;
        buffer << std::cin.rdbuf();
        std::string payload = buffer.str();
        auto file = extract_json_string(payload, "file");
        auto directory = extract_json_string(payload, "directory");
        if (!file || !directory) {
            std::cerr << "missing file/directory in JSON payload" << std::endl;
            return 3;
        }
        std::filesystem::path target = std::filesystem::path(*file);
        if (!target.is_absolute()) {
            target = std::filesystem::path(*directory) / target;
        }
        std::ifstream input(target);
        if (!input) {
            std::cerr << "unable to open source file" << std::endl;
            return 4;
        }
        std::ostringstream content;
        content << input.rdbuf();
        std::filesystem::path rel = std::filesystem::path(*file);
#if defined(CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING)
        clang_tooling_observer::ObserverState state;
        auto args = extract_json_array_strings(payload, "arguments");
        if (!args.empty()) args.erase(args.begin());
        if (std::find(args.begin(), args.end(), "-xc++") == args.end()) args.push_back("-xc++");
        if (clang_tooling_observer::run_observer(content.str(), args, rel.lexically_normal().generic_string(), state)) {
            std::vector<IncludeItem> observed_includes;
            for (const auto& include_name : state.includes) observed_includes.push_back({include_name, module_name_from_include(include_name)});
            std::vector<SymbolItem> observed_symbols;
            for (const auto& item : state.symbols) {
                observed_symbols.push_back({item.kind, item.name, item.qualified_name.substr(module_name_from_path(rel.lexically_normal().generic_string()).size() + 1), item.qualified_name, fnv1a_hex(repo_id + ":" + module_name_from_path(rel.lexically_normal().generic_string()) + ":" + item.qualified_name.substr(module_name_from_path(rel.lexically_normal().generic_string()).size() + 1) + ":" + item.kind), item.signature, item.source_kind, item.bases, static_cast<int>(item.line_start), static_cast<int>(item.line_end)});
            }
            std::cout << build_observe_v1(rel.lexically_normal().generic_string(), content.str(), observed_includes, observed_symbols) << std::endl;
            return 0;
        }
#endif
        std::cout << build_observe_v1(rel.lexically_normal().generic_string(), content.str()) << std::endl;
        return 0;
    }
    std::cerr << "code_rag_cpp_observer scaffold is present but full libTooling observation is not yet implemented in this binary." << std::endl;
    return 2;
}
