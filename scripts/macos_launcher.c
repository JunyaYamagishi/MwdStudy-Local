#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int parent_directory(char *path) {
    char *separator = strrchr(path, '/');
    if (separator == NULL || separator == path) {
        return -1;
    }
    *separator = '\0';
    return 0;
}

int main(void) {
    char executable_buffer[PATH_MAX];
    uint32_t executable_size = sizeof(executable_buffer);
    if (_NSGetExecutablePath(executable_buffer, &executable_size) != 0) {
        fprintf(stderr, "MedStudy Local: executable path is too long.\n");
        return 1;
    }

    char resolved_executable[PATH_MAX];
    if (realpath(executable_buffer, resolved_executable) == NULL) {
        fprintf(stderr, "MedStudy Local: cannot resolve executable path: %s\n", strerror(errno));
        return 1;
    }

    char contents_path[PATH_MAX];
    if (snprintf(contents_path, sizeof(contents_path), "%s", resolved_executable) >= (int)sizeof(contents_path)
        || parent_directory(contents_path) != 0
        || parent_directory(contents_path) != 0) {
        fprintf(stderr, "MedStudy Local: invalid app bundle structure.\n");
        return 1;
    }

    char app_root[PATH_MAX];
    char python_config[PATH_MAX];
    if (snprintf(app_root, sizeof(app_root), "%s/Resources/app", contents_path) >= (int)sizeof(app_root)
        || snprintf(python_config, sizeof(python_config), "%s/Resources/python-path.txt", contents_path) >= (int)sizeof(python_config)) {
        fprintf(stderr, "MedStudy Local: resource path is too long.\n");
        return 1;
    }

    FILE *config = fopen(python_config, "r");
    if (config == NULL) {
        fprintf(stderr, "MedStudy Local: python-path.txt is missing.\n");
        return 1;
    }
    char python_path[PATH_MAX];
    if (fgets(python_path, sizeof(python_path), config) == NULL) {
        fclose(config);
        fprintf(stderr, "MedStudy Local: python path is empty.\n");
        return 1;
    }
    fclose(config);
    python_path[strcspn(python_path, "\r\n")] = '\0';

    if (chdir(app_root) != 0) {
        fprintf(stderr, "MedStudy Local: cannot open app resources: %s\n", strerror(errno));
        return 1;
    }

    char *const arguments[] = {python_path, "main.py", NULL};
    execv(python_path, arguments);
    fprintf(stderr, "MedStudy Local: cannot start Python: %s\n", strerror(errno));
    return 1;
}
