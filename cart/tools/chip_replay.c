#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "customs.h"

static int is_space(char c)
{
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

int main(int argc, char **argv)
{
    FILE *f;
    char line[512];
    unsigned long frame = 0;
    unsigned long compared = 0;
    unsigned long mismatches = 0;
    int is50;
    struct c50xx c50;

    if (argc != 3)
        return 2;
    is50 = (strcmp(argv[1], "50xx") == 0);
    if (!is50 && strcmp(argv[1], "51xx") != 0)
        return 2;

    f = fopen(argv[2], "r");
    if (!f) {
        perror(argv[2]);
        return 1;
    }

    if (is50)
        c50xx_reset(&c50);
    else
        c51xx_reset();

    while (fgets(line, sizeof(line), f)) {
        char *p = line;

        while (is_space(*p))
            p++;
        if (*p == '\0')
            continue;

        if (p[0] == 'F' && is_space(p[1])) {
            unsigned long fr;
            unsigned in0, in1;
            if (sscanf(p, "F %lu %x %x", &fr, &in0, &in1) == 3) {
                frame = fr;
                if (is50)
                    c50xx_frame(&c50);
                else
                    c51xx_frame((uint8_t)in0, (uint8_t)in1);
            }
        } else if (p[0] == 'T' && is_space(p[1])) {
            char *save = NULL;
            char *tok;
            unsigned ctrl;
            char rw;
            unsigned k = 0;

            tok = strtok_r(p, " \t\r\n", &save);   /* "T" */
            tok = strtok_r(NULL, " \t\r\n", &save);
            if (!tok)
                continue;
            ctrl = (unsigned)strtoul(tok, NULL, 16);
            tok = strtok_r(NULL, " \t\r\n", &save);
            if (!tok)
                continue;
            rw = tok[0];

            if (is50)
                c50xx_select(&c50, (uint8_t)ctrl);
            else
                c51xx_select((uint8_t)ctrl);

            while ((tok = strtok_r(NULL, " \t\r\n", &save)) != NULL) {
                unsigned want = (unsigned)strtoul(tok, NULL, 16);
                if (rw == 'W') {
                    if (is50)
                        c50xx_write(&c50, (uint8_t)want);
                    else
                        c51xx_write((uint8_t)want);
                } else if (rw == 'R') {
                    uint8_t got = is50 ? c50xx_read(&c50) : c51xx_read();
                    compared++;
                    if (got != (uint8_t)want) {
                        mismatches++;
                        if (mismatches <= 20)
                            printf("frame %lu: byte %u of T %02x R: got %02x want %02x\n",
                                   frame, k, ctrl, got, want);
                    }
                    k++;
                }
            }
        }
    }

    fclose(f);
    printf("compared %lu bytes, %lu mismatches\n", compared, mismatches);
    return 0;
}
